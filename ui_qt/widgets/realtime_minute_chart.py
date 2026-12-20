"""以既有離線 TradingView 資產呈現當日分鐘 K。"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app_module.realtime_market import MinuteCandle, aggregate_candles
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.overview_minutes import MinutePlot, TAIPEI, sessions
from ui_qt.widgets.lightweight_stock_chart import (
    HAS_QTWEBENGINE, QWebEnginePage, QWebEngineProfile, QWebEngineView,
    _LocalOnlyRequestInterceptor,
)


_HTML = Path(__file__).with_name("realtime_minute_chart.html")


class _MinuteChartPage(QWebEnginePage):
    def acceptNavigationRequest(self, url: QUrl, _kind: Any, is_main_frame: bool) -> bool:  # noqa: N802
        if not is_main_frame or url.scheme() != "file":
            return False
        try:
            return Path(url.toLocalFile()).resolve() == _HTML.resolve()
        except (OSError, ValueError):
            return False

    def createWindow(self, _kind: Any) -> None:  # noqa: N802
        return None


class RealtimeMinuteChart(QWidget):
    failed = Signal(str)
    _INTERVALS: tuple[tuple[int, str], ...] = (
        (1, "1分"),
        (5, "5分"),
        (15, "15分"),
        (30, "30分"),
        (60, "60分"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ready = False
        self._failed = False
        self._dirty = False
        self._shutdown_started = False
        self._symbol = ""
        self._rows: tuple[MinuteCandle, ...] = ()
        self._sent_rows: tuple[MinuteCandle, ...] = ()
        self._sent_type = ""
        self._message = ""
        self._pending_reset = False
        self._interval = 1
        self._chart_type = "candlestick"
        self._profile = None
        self._interceptor = None
        self._page = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)
        self._pill_style = (
            f"QPushButton {{ padding: 2px 8px; min-height: 22px; font-size: 8.5pt; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; }} "
            f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.app_bg}; "
            f"border-color: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
        )
        self._interval_group = QButtonGroup(self)
        self._interval_group.setExclusive(True)
        self._interval_buttons: dict[int, QPushButton] = {}
        for minutes, label in self._INTERVALS:
            btn = QPushButton(label, self)
            btn.setCheckable(True)
            btn.setChecked(minutes == 1)
            btn.setStyleSheet(self._pill_style)
            btn.clicked.connect(lambda _checked, m=minutes: self.set_interval(m))
            self._interval_group.addButton(btn, minutes)
            self._interval_buttons[minutes] = btn
            toolbar.addWidget(btn)

        toolbar.addSpacing(8)
        self._type_group = QButtonGroup(self)
        self._type_group.setExclusive(True)
        self.candle_type_button = QPushButton("K線", self)
        self.candle_type_button.setCheckable(True)
        self.candle_type_button.setChecked(True)
        self.candle_type_button.setStyleSheet(self._pill_style)
        self.candle_type_button.clicked.connect(lambda: self.set_chart_type("candlestick"))
        self._type_group.addButton(self.candle_type_button)
        toolbar.addWidget(self.candle_type_button)

        self.area_type_button = QPushButton("走勢", self)
        self.area_type_button.setCheckable(True)
        self.area_type_button.setStyleSheet(self._pill_style)
        self.area_type_button.clicked.connect(lambda: self.set_chart_type("area"))
        self._type_group.addButton(self.area_type_button)
        toolbar.addWidget(self.area_type_button)

        toolbar.addSpacing(6)
        self.status = QLabel("等待當日分鐘 K 線。", self)
        self.status.setWordWrap(True)
        self.status.setAccessibleName("分鐘 K 線狀態")
        self.status.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt;")
        toolbar.addWidget(self.status, 1)
        layout.addLayout(toolbar)
        self._layout = layout
        self._placeholder = QLabel("選取股票後，有當日成交資料時會在這裡顯示分時圖。", self)
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setWordWrap(True)
        self._placeholder.setMinimumHeight(132)
        self._placeholder.setMaximumHeight(180)
        self._placeholder.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; padding: 12px;"
        )
        layout.addWidget(self._placeholder, 1)

        self.web_view = None
        self._native_plot: MinutePlot | None = None
        if not HAS_QTWEBENGINE or not _HTML.is_file():
            self._failed = True
            self.status.setText("互動圖表無法使用，報價仍可查看。")
            self._placeholder.setText(self.status.text())
            return

    def use_native_plot(self) -> None:
        self._native_plot = MinutePlot()
        self._native_plot.hide()
        self._layout.addWidget(self._native_plot, 1)
        self._failed = False
        self._refresh_status()
        self._send()

    def _ensure_web_view(self) -> None:
        """首次實際顯示時才建立 QWebEngineView，避免隱藏分頁預先佔用渲染行程。"""
        if self._shutdown_started or self._failed or self.web_view is not None:
            return
        if not HAS_QTWEBENGINE or not _HTML.is_file():
            self._failed = True
            self.status.setText("互動圖表無法使用，報價仍可查看。")
            return
        self._profile = QWebEngineProfile(self)
        self._interceptor = _LocalOnlyRequestInterceptor(self)
        self._profile.setUrlRequestInterceptor(self._interceptor)
        self.web_view = QWebEngineView(self)
        self._page = _MinuteChartPage(self._profile, self)
        self._page.setBackgroundColor(QColor(MIDNIGHT_ANALYST.surface_1))
        self.web_view.setPage(self._page)
        self.web_view.setMinimumHeight(220)
        self.web_view.setAccessibleName("富邦分鐘 K 線與成交量圖")
        self.web_view.loadFinished.connect(self._loaded)
        self._layout.addWidget(self.web_view, 1)
        self.web_view.setUrl(QUrl.fromLocalFile(str(_HTML)))

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        if self._dirty or self._rows:
            self._send()

    def begin_shutdown(self) -> None:
        """關閉或離開視圖前停止 WebEngine 頁面與釋放資源。"""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._ready = False
        self._dirty = False
        web_view = self.web_view
        self.web_view = None
        if web_view is not None:
            try:
                web_view.loadFinished.disconnect(self._loaded)
            except (RuntimeError, TypeError):
                pass
            try:
                web_view.stop()
            except RuntimeError:
                pass
            web_view.deleteLater()
        if self._page is not None:
            try:
                self._page.deleteLater()
            except RuntimeError:
                pass
            self._page = None
        if self._profile is not None:
            try:
                self._profile.setUrlRequestInterceptor(None)
                self._profile.deleteLater()
            except RuntimeError:
                pass
            self._profile = None
        self._interceptor = None

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    def set_interval(self, minutes: int) -> None:
        if type(minutes) is not int or minutes not in self._interval_buttons:
            return
        if minutes == self._interval:
            return
        self._interval = minutes
        btn = self._interval_buttons.get(minutes)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self._pending_reset = True
        self._refresh_status()
        self._send()

    def set_chart_type(self, chart_type: str) -> None:
        if chart_type not in {"candlestick", "area"} or chart_type == self._chart_type:
            return
        self._chart_type = chart_type
        self.candle_type_button.setChecked(chart_type == "candlestick")
        self.area_type_button.setChecked(chart_type == "area")
        self._refresh_status()
        self._send()

    def _refresh_status(self) -> None:
        if self._failed:
            return
        if self._rows:
            mode = "K" if self._chart_type == "candlestick" else "走勢"
            self.status.setText(f"富邦 {self._interval} 分 {mode}｜台北時間｜量單位依商品而異")
        else:
            self.status.setText(self._message or "等待當日分鐘 K 線。")

    def set_candles(self, symbol: str, rows: tuple[MinuteCandle, ...], message: str = "") -> None:
        reset = symbol != self._symbol
        self._symbol, self._rows, self._message = symbol, rows, message
        self._pending_reset = self._pending_reset or reset
        self._refresh_status()
        self._send()

    def _show_chart_failure(self, reason: str) -> None:
        self._failed = True
        if self.web_view is not None:
            self.web_view.hide()
        self.status.setText("互動圖表載入失敗，五檔與報價仍可查看。")
        self._placeholder.setText(reason)
        self._placeholder.show()
        self.failed.emit(reason)

    def _loaded(self, success: bool) -> None:
        if self._shutdown_started:
            return
        if not success or self.web_view is None:
            self._show_chart_failure("圖表頁面載入失敗")
            return
        self.web_view.page().runJavaScript(
            "document.documentElement.dataset.state || 'failed'", self._confirm_ready,
        )

    def _confirm_ready(self, state: object) -> None:
        if self._shutdown_started:
            return
        self._ready = state == "ready"
        self._sent_rows = ()
        if not self._ready:
            self._show_chart_failure("圖表函式庫載入失敗")
            return
        self._send()

    def _send(self) -> None:
        if self._shutdown_started or self._failed:
            return
        if self._native_plot is not None:
            days = sessions((), aggregate_candles(self._rows, self._interval), datetime.now(TAIPEI), 1)
            self._native_plot.display(days, None, False, candles=self._chart_type == "candlestick")
            self._native_plot.setVisible(bool(days))
            self._placeholder.setText(self._message or "等待當日分鐘 K 線。")
            self._placeholder.setVisible(not days)
            return
        if not self.isVisible():
            self._dirty = True
            return
        if not self._rows:
            self._sent_rows = ()
            if self.web_view is not None:
                self.web_view.hide()
            self._placeholder.show()
            self._dirty = False
            return
        self._placeholder.hide()
        self._ensure_web_view()
        if self.web_view is not None:
            self.web_view.show()
        if not self._ready or self.web_view is None:
            self._dirty = True
            return
        self._dirty = False
        source_rows = aggregate_candles(self._rows, self._interval)
        # 只在已傳送的歷史完全相符時更新尾端。回補、換股與量值消失須全量重設。
        prior = self._sent_rows
        incremental = False
        if prior and not self._pending_reset and self._sent_type == self._chart_type:
            if prior == source_rows:
                return
            last = source_rows[-1]
            incremental = (
                (last.time > prior[-1].time and prior == source_rows[:-1])
                or (last.time == prior[-1].time and prior[:-1] == source_rows[:-1]
                    and (last.volume is not None or prior[-1].volume is None))
            )
        rows = []
        for row in (source_rows[-1:] if incremental else source_rows):
            prices = [float(value) for value in (row.open, row.high, row.low, row.close)]
            if not all(math.isfinite(value) for value in prices):
                self.status.setText("部分分鐘 K 數值無法顯示，請以報價核對。")
                continue
            rows.append({"time": row.time, "open": prices[0], "high": prices[1],
                         "low": prices[2], "close": prices[3], "volume": row.volume})
        payload = json.dumps(rows, allow_nan=False, separators=(",", ":"))
        self._sent_type = self._chart_type
        self._sent_rows = source_rows if len(rows) == (1 if incremental else len(source_rows)) else ()
        if incremental:
            if rows:
                self.web_view.page().runJavaScript(f"window.baldrMinuteTail({payload}[0])")
            return
        reset = "true" if self._pending_reset else "false"
        self._pending_reset = False
        chart_type = json.dumps(self._chart_type)
        self.web_view.page().runJavaScript(f"window.baldrMinuteData({payload},{reset},{chart_type})")
