"""以既有離線 TradingView 資產呈現當日分鐘 K。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app_module.realtime_market import MinuteCandle, aggregate_candles
from ui_qt.theme import MIDNIGHT_ANALYST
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
        self._symbol = ""
        self._rows: tuple[MinuteCandle, ...] = ()
        self._message = ""
        self._pending_reset = False
        self._interval = 1
        self._chart_type = "candlestick"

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

        self.web_view = None
        if not HAS_QTWEBENGINE or not _HTML.is_file():
            self._failed = True
            self.status.setText("互動圖表無法使用，報價仍可查看。")
            return
        self._profile = QWebEngineProfile(self)
        self._interceptor = _LocalOnlyRequestInterceptor(self)
        self._profile.setUrlRequestInterceptor(self._interceptor)
        self.web_view = QWebEngineView(self)
        self._page = _MinuteChartPage(self._profile, self)
        self.web_view.setPage(self._page)
        self.web_view.setMinimumHeight(280)
        self.web_view.setAccessibleName("富邦分鐘 K 線與成交量圖")
        self.web_view.loadFinished.connect(self._loaded)
        layout.addWidget(self.web_view, 1)
        self.web_view.setUrl(QUrl.fromLocalFile(str(_HTML)))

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

    def _loaded(self, success: bool) -> None:
        if not success or self.web_view is None:
            self._failed = True
            self.status.setText("互動圖表載入失敗，五檔與報價仍可查看。")
            self.failed.emit("圖表頁面載入失敗")
            return
        self.web_view.page().runJavaScript(
            "document.documentElement.dataset.state || 'failed'", self._confirm_ready,
        )

    def _confirm_ready(self, state: object) -> None:
        self._ready = state == "ready"
        if not self._ready:
            self._failed = True
            self.status.setText("互動圖表載入失敗，五檔與報價仍可查看。")
            self.failed.emit("圖表函式庫載入失敗")
            return
        self._send()

    def _send(self) -> None:
        if not self._ready or self.web_view is None:
            return
        source_rows = aggregate_candles(self._rows, self._interval)
        rows = []
        for row in source_rows:
            prices = [float(value) for value in (row.open, row.high, row.low, row.close)]
            if not all(math.isfinite(value) for value in prices):
                self.status.setText("部分分鐘 K 數值無法顯示，請以報價核對。")
                continue
            rows.append({"time": row.time, "open": prices[0], "high": prices[1],
                         "low": prices[2], "close": prices[3], "volume": row.volume})
        payload = json.dumps(rows, allow_nan=False, separators=(",", ":"))
        reset = "true" if self._pending_reset else "false"
        self._pending_reset = False
        chart_type = json.dumps(self._chart_type)
        self.web_view.page().runJavaScript(f"window.baldrMinuteData({payload},{reset},{chart_type})")
