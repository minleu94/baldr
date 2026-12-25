"""決策工作台（Workbench）專用繪圖與佈局輔助元件。

此模組由 ``ui_qt.views.workbench_view`` 抽離，不得反向 import
``ui_qt.views.workbench_view``。所有視覺元件只依賴 PySide6 與主題 token。
"""

from __future__ import annotations

from collections.abc import Callable
from math import ceil
from typing import Any

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QSizePolicy,
    QTabBar,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


class _WorkbenchTabs(QWidget):
    """頁籤只呈現目前內容，讓外層捲頁依可見元件計算尺寸。"""

    def __init__(self) -> None:
        super().__init__()
        self._tab_bar = QTabBar(self)
        self._tab_bar.setUsesScrollButtons(True)
        self._tab_bar.setExpanding(False)
        self._tab_bar.setDrawBase(False)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._layout.addWidget(self._tab_bar)
        self._layout.addStretch()
        self._pages: list[QWidget] = []
        self._tab_bar.currentChanged.connect(self._show_page)

    def addTab(self, page: QWidget, title: str) -> None:  # noqa: N802 - Qt API
        self._pages.append(page)
        self._layout.insertWidget(self._layout.count() - 1, page)
        page.hide()
        self._tab_bar.addTab(title)

    def _show_page(self, index: int) -> None:
        for page_index, page in enumerate(self._pages):
            page.setVisible(page_index == index)

    def tabBar(self) -> QTabBar:  # noqa: N802 - Qt API
        return self._tab_bar

    def widget(self, index: int) -> QWidget:
        return self._pages[index]

    def currentWidget(self) -> QWidget:  # noqa: N802 - Qt API
        return self._pages[self._tab_bar.currentIndex()]

    def setCurrentWidget(self, widget: QWidget) -> None:  # noqa: N802 - Qt API
        self._tab_bar.setCurrentIndex(self._pages.index(widget))


class _ContentSizedAdviceTextBrowser(QTextBrowser):
    """讓 Advice 完整判讀依內容展開，避免工作台內再套一層文字捲軸。"""

    content_height_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(80)
        self.setMaximumHeight(16777215)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._resize_pending = False
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._fit_document_height)

    def setPlainText(self, text: str) -> None:  # noqa: N802 - Qt API
        super().setPlainText(text)
        self._schedule_content_resize()

    def setHtml(self, text: str) -> None:  # noqa: N802 - Qt API
        super().setHtml(text)
        self._schedule_content_resize()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._schedule_content_resize()

    def _schedule_content_resize(self) -> None:
        if self._resize_pending:
            return
        self._resize_pending = True
        self._resize_timer.start(0)

    def _fit_document_height(self) -> None:
        self._resize_pending = False
        width = max(1, self.viewport().width())
        self.document().setTextWidth(width)
        document_height = self.document().documentLayout().documentSize().height()
        margins = self.contentsMargins()
        target_height = (
            ceil(document_height)
            + margins.top()
            + margins.bottom()
            + 2 * self.frameWidth()
            + 8
        )
        if target_height != self.minimumHeight():
            self.setMinimumHeight(target_height)
            self.content_height_changed.emit()


class _HomeBreadthDonutWidget(QWidget):
    """以同一分類分母繪製市場廣度環狀圖；缺少資料時明確顯示未知，不補零。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._advancing: int | None = None
        self._declining: int | None = None
        self._unchanged: int | None = None
        self._quality: str = "missing"
        self.setMinimumSize(112, 112)
        self.setMaximumSize(136, 136)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAccessibleName("今日總覽市場廣度環狀圖")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, 120)

    def set_counts(
        self,
        advancing: int | None,
        declining: int | None,
        unchanged: int | None,
        *,
        quality: str = "observed",
    ) -> None:
        valid = (
            type(advancing) is int
            and advancing >= 0
            and type(declining) is int
            and declining >= 0
            and type(unchanged) is int
            and unchanged >= 0
            and (advancing + declining + unchanged) > 0
        )
        if valid:
            self._advancing = advancing
            self._declining = declining
            self._unchanged = unchanged
            total = advancing + declining + unchanged
            self.setToolTip(
                f"分類股票合計 {total:,} 家：上漲 {advancing:,} 家｜"
                f"下跌 {declining:,} 家｜平盤 {unchanged:,} 家（品質：{quality}）"
            )
        else:
            self._advancing = None
            self._declining = None
            self._unchanged = None
            self.setToolTip("市場廣度尚未載入完整分類家數；不以 0 代替未知。")
        self._quality = str(quality or "missing")
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        # 畫筆以路徑為中心延伸，須把半個線寬與反鋸齒邊距留在元件內。
        side = (min(self.width(), self.height()) - 4.0) / 1.16
        if side <= 16:
            return
        rect = QRectF(
            (self.width() - side) / 2.0,
            (self.height() - side) / 2.0,
            side,
            side,
        )
        ring_pen_width = max(10.0, side * 0.16)
        base_pen = QPen(QColor(MIDNIGHT_ANALYST.surface_3), ring_pen_width)
        base_pen.setCapStyle(Qt.FlatCap)
        painter.setPen(base_pen)
        painter.drawEllipse(rect)

        total = 0
        if (
            self._advancing is not None
            and self._declining is not None
            and self._unchanged is not None
        ):
            total = self._advancing + self._declining + self._unchanged

        if total > 0:
            segments = (
                (self._advancing or 0, MIDNIGHT_ANALYST.market_up),
                (self._declining or 0, MIDNIGHT_ANALYST.market_down),
                (self._unchanged or 0, MIDNIGHT_ANALYST.market_flat),
            )
            start_angle_16 = 90 * 16
            for count, color_hex in segments:
                if count <= 0:
                    continue
                span_16 = -int(round((count / total) * 360.0 * 16.0))
                if span_16 == 0:
                    continue
                seg_pen = QPen(QColor(color_hex), ring_pen_width)
                seg_pen.setCapStyle(Qt.FlatCap)
                painter.setPen(seg_pen)
                painter.drawArc(rect, start_angle_16, span_16)
                start_angle_16 += span_16

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        primary_font = QFont(self.font())
        primary_font.setPointSize(10)
        primary_font.setBold(True)
        painter.setFont(primary_font)
        center_text = f"{total:,} 家" if total > 0 else "未知"
        painter.drawText(
            rect.adjusted(0, -10, 0, 0),
            Qt.AlignCenter,
            center_text,
        )
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        sub_font = QFont(self.font())
        sub_font.setPointSize(8)
        painter.setFont(sub_font)
        sub_text = "分類合計" if total > 0 else "尚未載入"
        painter.drawText(
            rect.adjusted(0, 14, 0, 12),
            Qt.AlignCenter,
            sub_text,
        )


class _HomeResponsiveResizeFilter(QObject):
    """在工作台寬度改變時觸發外部方向同步回呼，不直接耦合特定 View 類別。"""

    def __init__(
        self,
        target: Any,
        *,
        on_resize: Callable[[], None] | None = None,
    ) -> None:
        parent = target if isinstance(target, QObject) else None
        super().__init__(parent)
        self._view = target
        if on_resize is not None:
            self._on_resize: Callable[[], None] = on_resize
        elif callable(target):
            self._on_resize = target
        else:
            self._on_resize = target._sync_home_visual_orientation

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self._on_resize()
        return False


class _HomeDualForceBarWidget(QWidget):
    """視覺化多空力道對比條（+DI vs -DI），缺值時保持中性空軌。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plus_di: float | None = None
        self._minus_di: float | None = None
        self.setFixedHeight(10)

    def set_values(self, plus_di: float | None, minus_di: float | None) -> None:
        self._plus_di = plus_di
        self._minus_di = minus_di
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(0.0, 1.0, float(self.width()), float(self.height() - 2))
        if rect.width() <= 4:
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(rect, 4.0, 4.0)
        if self._plus_di is None or self._minus_di is None:
            return
        total = max(0.0, self._plus_di) + max(0.0, self._minus_di)
        if total <= 0.0:
            return
        bull_ratio = max(0.0, self._plus_di) / total
        bull_w = rect.width() * bull_ratio
        if bull_w >= 2.0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.market_up))
            painter.drawRoundedRect(
                QRectF(rect.left(), rect.top(), bull_w, rect.height()), 4.0, 4.0
            )
        bear_w = rect.width() - bull_w
        if bear_w >= 2.0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.market_down))
            painter.drawRoundedRect(
                QRectF(
                    rect.left() + bull_w + 1.0,
                    rect.top(),
                    max(0.0, bear_w - 1.0),
                    rect.height(),
                ),
                4.0,
                4.0,
            )


class _HomeProgressStripWidget(QWidget):
    """精簡單條進度顯示（例如證據成熟率）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ratio: float | None = None
        self.setFixedHeight(8)

    def set_ratio(self, ratio: float | None) -> None:
        if ratio is None:
            self._ratio = None
        else:
            self._ratio = max(0.0, min(1.0, float(ratio)))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
        if rect.width() <= 4:
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(rect, 3.5, 3.5)
        if self._ratio is not None and self._ratio > 0.0:
            fill_w = max(4.0, rect.width() * self._ratio)
            painter.setBrush(QColor(MIDNIGHT_ANALYST.accent))
            painter.drawRoundedRect(
                QRectF(rect.left(), rect.top(), fill_w, rect.height()), 3.5, 3.5
            )


class _HomeDivergingBarWidget(QWidget):
    """以中線為 0 軸的產業超額報酬正負長條圖。"""

    def __init__(
        self, value_bp: int, max_abs_bp: int, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._value_bp = int(value_bp)
        self._max_abs_bp = max(1, int(max_abs_bp))
        self.setFixedHeight(12)
        self.setMinimumWidth(68)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        if w <= 8:
            return
        mid = w / 2.0
        track = QRectF(0.0, 2.0, w, h - 4.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(track, 3.0, 3.0)
        frac = min(1.0, abs(self._value_bp) / float(self._max_abs_bp))
        bar_w = max(3.0, (mid - 2.0) * frac) if self._value_bp != 0 else 0.0
        if self._value_bp > 0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.market_up))
            painter.drawRoundedRect(QRectF(mid + 1.0, 2.0, bar_w, h - 4.0), 3.0, 3.0)
        elif self._value_bp < 0:
            painter.setBrush(QColor(MIDNIGHT_ANALYST.market_down))
            painter.drawRoundedRect(
                QRectF(mid - 1.0 - bar_w, 2.0, bar_w, h - 4.0), 3.0, 3.0
            )
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1.0))
        painter.drawLine(int(mid), 1, int(mid), int(h - 1))
