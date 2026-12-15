"""Offline Lightweight Charts host for an already projected stock chart DTO."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
import json
import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QUrl, QTimer, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from app_module.stock_research_chart_payload import StockChartPayloadDTO
from app_module.stock_research_report_dtos import StockPricePointDTO
from ui_qt.stock_research_chart_indicators import (
    DisplayIndicatorSeries,
    derive_display_indicators,
)
from ui_qt.theme import MIDNIGHT_ANALYST

try:
    from PySide6.QtWebEngineCore import (
        QWebEnginePage,
        QWebEngineProfile,
        QWebEngineUrlRequestInterceptor,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebChannel import QWebChannel

    HAS_QTWEBENGINE = True
except ImportError:
    QWebEngineView = None
    QWebEnginePage = QObject
    QWebEngineProfile = None
    QWebEngineUrlRequestInterceptor = QObject
    QWebChannel = None
    HAS_QTWEBENGINE = False


_HTML_PATH = Path(__file__).with_name("lightweight_stock_chart.html")
_UI_QT_ROOT = _HTML_PATH.parents[1].resolve()


class _LocalOnlyRequestInterceptor(QWebEngineUrlRequestInterceptor):
    """Allow only local application resources; block all remote schemes."""

    def interceptRequest(self, info: Any) -> None:  # noqa: N802 - Qt override
        url = info.requestUrl()
        scheme = url.scheme().lower()
        allowed = scheme in {"qrc", "data", "blob", "about"}
        if scheme == "file":
            try:
                Path(url.toLocalFile()).resolve().relative_to(_UI_QT_ROOT)
                allowed = True
            except (OSError, ValueError):
                allowed = False
        if not allowed:
            info.block(True)


class _LocalChartPage(QWebEnginePage):
    """Restrict main-frame navigation to the named local HTML document."""

    blockedExternalNavigation = Signal()

    def acceptNavigationRequest(self, url: QUrl, _kind: Any, is_main_frame: bool) -> bool:  # noqa: N802
        if is_main_frame and url.scheme() == "file":
            try:
                return Path(url.toLocalFile()).resolve() == _HTML_PATH.resolve()
            except (OSError, ValueError):
                pass
        self.blockedExternalNavigation.emit()
        return False

    def createWindow(self, _kind: Any) -> None:  # noqa: N802 - Qt override
        self.blockedExternalNavigation.emit()
        return None


class _ChartBridge(QObject):
    """Small local Qt WebChannel bridge for pointer date selection."""

    def __init__(self, owner: "LightweightStockChartWidget") -> None:
        super().__init__(owner)
        self._owner = owner
        self._last_emitted_date = ""
        self._last_emitted_visible_range: tuple[str, str] | None = None
        self._pending_date = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._emit_pending_date)

    @Slot(str)
    def selectDate(self, data_date: str) -> None:  # noqa: N802 - WebChannel API
        if (
            not _valid_date(data_date, self._owner._data.get("cutoffDate", ""))
            or data_date not in self._owner._visible_dates
        ):
            return
        if data_date == self._last_emitted_date:
            self._pending_date = ""
            self._timer.stop()
            return
        self._pending_date = data_date
        if not self._timer.isActive():
            self._timer.start()

    def _emit_pending_date(self) -> None:
        if self._pending_date and self._pending_date != self._last_emitted_date:
            self._last_emitted_date = self._pending_date
            self._owner.dateSelected.emit(self._pending_date)
        self._pending_date = ""

    @Slot(str, str)
    def reportVisibleDateRange(self, first_date: str, last_date: str) -> None:  # noqa: N802
        visible_dates = self._owner._chart_dates
        if (
            first_date == last_date == ""
            or first_date in visible_dates
            and last_date in visible_dates
            and first_date <= last_date
        ):
            visible_range = (first_date, last_date)
        else:
            visible_range = ("", "")
        if visible_range == self._last_emitted_visible_range:
            return
        self._last_emitted_visible_range = visible_range
        if visible_range != ("", ""):
            self._owner._preserved_visible_range = visible_range
        self._owner.visibleDateRangeChanged.emit(*visible_range)


def _as_display_float(value: Decimal | int | None) -> float | None:
    """Convert exact DTO values to binary float only at the canvas boundary."""
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return converted if math.isfinite(converted) else None


def _valid_date(value: str, cutoff: str) -> bool:
    try:
        parsed = date.fromisoformat(value)
        limit = date.fromisoformat(cutoff)
    except (TypeError, ValueError):
        return False
    return parsed.isoformat() == value and parsed <= limit


def _reference_gap_indicator_note(gap_count: int) -> str:
    """說明指數參考圖示缺口不會改變個股收盤序列的指標計算。"""

    if gap_count <= 0:
        return ""
    return (
        "RSI／MACD 只按有行情的個股收盤序列計算；跨圖示缺口接續，不插值、不重置；"
        "缺口日期的指標留白。"
    )


def _build_chart_data(
    payload: StockChartPayloadDTO,
    visible_points: Sequence[StockPricePointDTO],
    indicator_source_points: Sequence[StockPricePointDTO],
    indicators: DisplayIndicatorSeries | None = None,
    reference_gap_dates: Sequence[str] = (),
) -> dict[str, Any]:
    """Build a JSON-only presentation projection; never derive finance logic here."""
    cutoff = payload.cutoff_date
    points = tuple(
        point for point in visible_points
        if _valid_date(point.data_date, cutoff)
    )
    source_points = tuple(
        point for point in indicator_source_points
        if _valid_date(point.data_date, cutoff)
    )
    closes = tuple(point.close_price for point in source_points)
    indicators = indicators or derive_display_indicators(closes)
    indicator_by_date = {
        point.data_date: index for index, point in enumerate(source_points)
    }
    price_rows: list[dict[str, Any]] = []
    for point in points:
        index = indicator_by_date.get(point.data_date)
        price_rows.append({
            "time": point.data_date,
            "open": _as_display_float(point.open_price),
            "high": _as_display_float(point.high_price),
            "low": _as_display_float(point.low_price),
            "close": _as_display_float(point.close_price),
            "volume": _as_display_float(point.volume),
            "rsi": (
                _as_display_float(indicators.rsi14[index])
                if index is not None else None
            ),
            "macd": (
                _as_display_float(indicators.macd[index])
                if index is not None else None
            ),
            "signal": (
                _as_display_float(indicators.signal[index])
                if index is not None else None
            ),
            "histogram": (
                _as_display_float(indicators.histogram[index])
                if index is not None else None
            ),
        })

    price_dates = {row["time"] for row in price_rows}
    first_price_date = min(price_dates, default="")
    last_price_date = max(price_dates, default="")
    gap_dates = sorted({
        value for value in reference_gap_dates
        if isinstance(value, str)
        and _valid_date(value, cutoff)
        and first_price_date < value < last_price_date
        and value not in price_dates
    })
    rows_by_date = {row["time"]: row for row in price_rows}
    for gap_date in gap_dates:
        rows_by_date[gap_date] = {
            "time": gap_date, "open": None, "high": None, "low": None,
            "close": None, "volume": None, "rsi": None, "macd": None,
            "signal": None, "histogram": None,
        }
    rows = [rows_by_date[key] for key in sorted(rows_by_date)]

    visible_dates = price_dates
    lines = []
    for line in payload.technical_lines:
        values = {item.data_date: item.value for item in line.points}
        lines.append({
            "key": line.key,
            "label": line.label,
            "values": [
                {
                    "time": row["time"],
                    "value": (
                        None if row["time"] in gap_dates
                        else _as_display_float(values.get(row["time"]))
                    ),
                }
                for row in rows
            ],
        })
    markers = []
    for marker in payload.verified_markers:
        if (
            marker.stock_code == payload.stock_code
            and _valid_date(marker.event_date, cutoff)
            and marker.event_date in visible_dates
        ):
            markers.append({
                "time": marker.event_date,
                "label": marker.label,
                "kind": marker.kind.value,
            })

    complete_ohlc_count = sum(
        all(row[key] is not None for key in ("open", "high", "low", "close"))
        for row in rows
    )
    has_complete_ohlc = complete_ohlc_count > 0
    has_volume = any(row["volume"] is not None for row in rows)
    mode = (
        "ohlc_volume" if has_complete_ohlc and has_volume
        else "ohlc" if has_complete_ohlc
        else "close"
    )
    return {
        "stockCode": payload.stock_code,
        "cutoffDate": cutoff,
        "mode": mode,
        "rows": rows,
        "technicalLines": lines,
        "verifiedMarkers": markers,
        "hasData": bool(price_rows),
        "ohlcCompleteCount": complete_ohlc_count,
        "ohlcMissingCount": len(price_rows) - complete_ohlc_count,
        "referenceGapDates": gap_dates,
        "referenceGapCount": len(gap_dates),
    }


class LightweightStockChartWidget(QWidget):
    """Offline chart widget; all inputs are existing pure DTO projections.

    ``set_data`` accepts an optional visible viewport and the full same-scope
    price history used to warm indicators. No query, prediction, or strategy
    work is performed by this widget. Pointer date changes are emitted at most
    once per 150 ms; keyboard selection is emitted immediately.
    """

    dateSelected = Signal(str)
    visibleDateRangeChanged = Signal(str, str)
    chartFailed = Signal(str)
    chartReady = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._payload: StockChartPayloadDTO | None = None
        self._visible_points: tuple[StockPricePointDTO, ...] = ()
        self._visible_dates: frozenset[str] = frozenset()
        self._chart_dates: frozenset[str] = frozenset()
        self._indicator_source_points: tuple[StockPricePointDTO, ...] = ()
        self._data: dict[str, Any] = {"rows": [], "hasData": False}
        self._selected_index = -1
        self._indicator_cache_key: tuple[Any, ...] | None = None
        self._indicator_cache = None
        self._request_serial = 0
        self._failure_reported_serial = -1
        self._failure_reason = ""
        self._page_loaded = False
        self._page_loading = False
        self._page_load_failed = False
        self._pending_send = False
        self._shutdown_started = False
        self._pending_visible_range: tuple[str, str] | None = None
        self._preserved_visible_range: tuple[str, str] | None = None
        self._last_scope_key: tuple[Any, ...] | None = None
        self._profile = None
        self._request_interceptor = None
        self._page = None
        self._web_channel = None
        self._setup_ui()
        if not self.is_available:
            QTimer.singleShot(
                0,
                lambda: self._report_chart_failure("本機圖表資產或 QtWebEngine 無法使用。"),
            )

    @property
    def is_available(self) -> bool:
        """Whether QtWebEngine and the local HTML and JS assets are present."""
        return bool(
            HAS_QTWEBENGINE
            and _HTML_PATH.is_file()
            and (_UI_QT_ROOT / "assets" / "lightweight-charts.standalone.production.js").is_file()
        )

    def _setup_ui(self) -> None:
        self.setObjectName("lightweightStockChartWidget")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("個股 K 線、成交量、RSI 與 MACD 圖")
        self.setAccessibleDescription(
            "可使用左右鍵選取日期，Home／End 到首末日，Esc 清除選取。"
            "游標移動後日期最多每 150 毫秒同步一次；鍵盤選取立即同步。"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.status_label = QLabel("尚未載入圖表資料。", self)
        self.status_label.setObjectName("lightweightStockChartStatus")
        self.status_label.setWordWrap(False)
        self.status_label.setAccessibleName("個股圖表狀態")
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        layout.addWidget(self.status_label)
        self.keyboard_hint_label = QLabel(
            "鍵盤：左右鍵逐日選取，Home／End 首末日，Esc 清除；"
            "滑鼠日期最多每 150 毫秒同步一次。", self
        )
        self.keyboard_hint_label.setObjectName("lightweightStockChartKeyboardHelp")
        self.keyboard_hint_label.setWordWrap(True)
        self.keyboard_hint_label.setAccessibleName("圖表鍵盤操作與日期同步說明")
        self.keyboard_hint_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
        )
        if not HAS_QTWEBENGINE:
            self.web_view = None
            self.fallback_label = QLabel(
                "互動圖表需要 QtWebEngine；下方同源精確價格資料仍可使用。", self
            )
            self.fallback_label.setWordWrap(True)
            self.fallback_label.setAccessibleName("互動圖表替代訊息")
            layout.addWidget(self.fallback_label)
            self._set_status("互動圖表無法載入（未安裝 QtWebEngine）。")
            return
        self._profile = QWebEngineProfile(self)
        self._request_interceptor = _LocalOnlyRequestInterceptor(self)
        self._profile.setUrlRequestInterceptor(self._request_interceptor)
        self.web_view = QWebEngineView(self)
        self._page = _LocalChartPage(self._profile, self)
        self.web_view.setPage(self._page)
        self.web_view.setMinimumSize(400, 360)
        self.web_view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.web_view.setAccessibleName("個股互動 K 線圖")
        self.web_view.setAccessibleDescription(self.accessibleDescription())
        self.web_view.page().setBackgroundColor(QColor(MIDNIGHT_ANALYST.app_bg))
        self._web_channel = QWebChannel(self.web_view.page())
        self._chart_bridge = _ChartBridge(self)
        self._web_channel.registerObject("baldrChartBridge", self._chart_bridge)
        self._chart_bridge._timer.stop()
        self._chart_bridge._pending_date = ""
        self.web_view.page().setWebChannel(self._web_channel)
        self._page.blockedExternalNavigation.connect(self._on_blocked_navigation)
        self.web_view.loadFinished.connect(self._on_load_finished)
        self.web_view.installEventFilter(self)
        self.setFocusProxy(self.web_view)
        layout.addWidget(self.web_view, 1)
        # 操作說明留在圖表下方，避免在研究頁首屏壓縮主要圖形。
        layout.addWidget(self.keyboard_hint_label)

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setToolTip(message)
        self.status_label.setAccessibleDescription(message)

    def set_data(
        self,
        payload: StockChartPayloadDTO,
        *,
        visible_points: Sequence[StockPricePointDTO] | None = None,
        indicator_source_points: Sequence[StockPricePointDTO] | None = None,
        reference_gap_dates: Sequence[str] = (),
    ) -> None:
        """Display a DTO projection; optional visible points support viewport slices."""
        self._request_serial += 1
        self._failure_reason = ""
        serial = self._request_serial
        self._payload = payload
        self._visible_points = tuple(
            payload.price_points if visible_points is None else visible_points
        )
        self._indicator_source_points = tuple(
            payload.price_points if indicator_source_points is None
            else indicator_source_points
        )
        first_pt = self._visible_points[0] if self._visible_points else None
        last_pt = self._visible_points[-1] if self._visible_points else None
        scope_key = (
            payload.stock_code,
            payload.cutoff_date,
            payload.source_context,
            len(self._visible_points),
            first_pt.data_date if first_pt is not None else "",
            last_pt.data_date if last_pt is not None else "",
            last_pt.close_price if last_pt is not None else None,
            len(payload.technical_lines),
            len(payload.verified_markers),
        )
        same_scope = scope_key == self._last_scope_key
        preserved_range = self._preserved_visible_range if same_scope else None
        if not same_scope:
            self._preserved_visible_range = None
            self._pending_visible_range = None
        self._last_scope_key = scope_key
        eligible_source_points = tuple(
            point for point in self._indicator_source_points
            if _valid_date(point.data_date, payload.cutoff_date)
        )
        cache_key = (
            payload.stock_code,
            payload.cutoff_date,
            payload.source_context,
            payload.source_context_status,
            payload.price_source_status,
            payload.price_hash_status,
            eligible_source_points,
        )
        if cache_key != self._indicator_cache_key:
            closes = tuple(point.close_price for point in eligible_source_points)
            self._indicator_cache = derive_display_indicators(closes)
            self._indicator_cache_key = cache_key
        self._data = _build_chart_data(
            payload, self._visible_points, self._indicator_source_points,
            self._indicator_cache,
            reference_gap_dates,
        )
        self._visible_dates = frozenset(
            point.data_date for point in self._visible_points
            if _valid_date(point.data_date, payload.cutoff_date)
        )
        self._chart_dates = frozenset(
            str(row["time"]) for row in self._data.get("rows", ())
            if isinstance(row, dict) and isinstance(row.get("time"), str)
        )
        self._selected_index = -1
        if (
            same_scope
            and preserved_range is not None
            and preserved_range[0] in self._visible_dates
            and preserved_range[1] in self._visible_dates
        ):
            self._pending_visible_range = preserved_range
        else:
            self._pending_visible_range = None
        if hasattr(self, "_chart_bridge"):
            self._chart_bridge._last_emitted_date = ""
            if not same_scope:
                self._chart_bridge._last_emitted_visible_range = None
            self._chart_bridge._pending_date = ""
            self._chart_bridge._timer.stop()
        if self._shutdown_started:
            return
        if self.web_view is None:
            self._set_status("互動圖表無法載入（未安裝 QtWebEngine）；價格資料未變更。")
            self._report_chart_failure("未安裝 QtWebEngine。", serial)
            return
        if not self.is_available:
            self.web_view.setUrl(QUrl("about:blank"))
            self._set_status("本機圖表 HTML 或 JS 資產缺少；請使用下方精確價格資料。")
            self._report_chart_failure("本機圖表 HTML 或 JavaScript 資產缺少。", serial)
            return
        if not self.isVisible():
            self._pending_send = True
            self._set_status("本機互動圖表待顯示時載入；數值資料保持原始 DTO 精度。")
            return
        self._pending_send = False
        if not self._page_loaded:
            self._set_status("本機互動圖表載入中；數值資料保持原始 DTO 精度。")
            if not self._page_loading:
                self._page_loading = True
                self.web_view.load(QUrl.fromLocalFile(str(_HTML_PATH.resolve())))
            return
        if self._page_load_failed:
            self._set_status("本機圖表頁面無法載入；下方精確價格資料仍可使用。")
            self._report_chart_failure("本機圖表 HTML 載入失敗。", serial)
            return
        self._send_data_to_page(serial)

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._pending_send or self._shutdown_started or self.web_view is None:
            return
        self._pending_send = False
        if not self.is_available:
            return
        if not self._page_loaded:
            self._set_status("本機互動圖表載入中；數值資料保持原始 DTO 精度。")
            if not self._page_loading:
                self._page_loading = True
                self.web_view.load(QUrl.fromLocalFile(str(_HTML_PATH.resolve())))
            return
        if not self._page_load_failed:
            self._send_data_to_page(self._request_serial)

    def begin_shutdown(self) -> None:
        """關閉或切換前停止 WebChannel timer、中斷載入並釋放 QWebEnginePage。"""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._pending_send = False
        self._request_serial += 1
        if hasattr(self, "_chart_bridge"):
            self._chart_bridge._timer.stop()
            self._chart_bridge._pending_date = ""
        if self._web_channel is not None and hasattr(self, "_chart_bridge"):
            try:
                self._web_channel.deregisterObject(self._chart_bridge)
            except RuntimeError:
                pass
        web_view = self.web_view
        self.web_view = None
        if web_view is not None:
            try:
                web_view.loadFinished.disconnect(self._on_load_finished)
            except (RuntimeError, TypeError):
                pass
            try:
                web_view.stop()
            except RuntimeError:
                pass
            web_view.deleteLater()
        if self._page is not None:
            try:
                self._page.blockedExternalNavigation.disconnect(self._on_blocked_navigation)
            except (RuntimeError, TypeError):
                pass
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
        self._request_interceptor = None
        self._web_channel = None

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.begin_shutdown()
        super().closeEvent(event)

    @property
    def display_mode(self) -> str:
        return str(self._data.get("mode", "close"))

    @property
    def failure_reason(self) -> str:
        """回傳目前資料載入已偵測的失敗原因。"""
        return self._failure_reason

    def set_visible_dates(self, first_date: str, last_date: str) -> None:
        """切換已載入的可見日期，不重新查詢或重新計算指標。"""
        if first_date not in self._visible_dates or last_date not in self._visible_dates:
            raise ValueError("可見日期不在目前圖表資料中")
        if first_date > last_date:
            raise ValueError("可見日期順序錯誤")
        self._pending_visible_range = (first_date, last_date)
        if self._page_loaded and self.web_view is not None:
            self.web_view.page().runJavaScript(
                "if (window.baldrSetVisibleDates) window.baldrSetVisibleDates("
                + json.dumps(first_date) + "," + json.dumps(last_date) + ")"
            )

    def _on_load_finished(self, succeeded: bool) -> None:
        self._page_loading = False
        if not succeeded or self.web_view is None:
            self._page_load_failed = True
            self._set_status("本機圖表頁面載入失敗；下方精確價格資料仍可使用。")
            self._report_chart_failure("本機圖表 HTML 載入失敗。", self._request_serial)
            return
        self._page_loaded = True
        focus_proxy = self.web_view.focusProxy()
        if focus_proxy is not None:
            focus_proxy.installEventFilter(self)
        self._send_data_to_page(self._request_serial)

    def _send_data_to_page(self, serial: int) -> None:
        if self.web_view is None or not self._page_loaded:
            return
        try:
            serialized = json.dumps(self._data, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            self._set_status("圖表資料 DTO 無法序列化；下方精確價格資料仍可使用。")
            self._report_chart_failure("圖表資料 DTO 無法序列化。", serial)
            return
        serialized = (
            serialized.replace("<", "\\u003c")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029")
        )
        self.web_view.page().runJavaScript(
            f"window.baldrSetData({serialized}) || 'pending'",
            lambda state, request_serial=serial: self._on_chart_state(state, request_serial),
        )

    def _on_blocked_navigation(self) -> None:
        self._set_status(
            "歸屬連結需要網路；此離線圖表未連線，請在外部瀏覽器另行開啟。"
        )

    def _report_chart_failure(self, reason: str, serial: int | None = None) -> None:
        request_serial = self._request_serial if serial is None else serial
        if (
            request_serial != self._request_serial
            or request_serial == self._failure_reported_serial
        ):
            return
        self._failure_reported_serial = request_serial
        self._failure_reason = reason
        self.chartFailed.emit(reason)

    def _on_chart_state(self, state: object, serial: int) -> None:
        if serial != self._request_serial:
            return
        if state == "ready":
            if not self._data.get("hasData"):
                self._set_status("目前沒有可繪製的價格資料。")
                return
            mode_text = (
                "收盤線（沒有完整 OHLC 列）" if self.display_mode == "close"
                else "K 線與成交量" if self.display_mode == "ohlc_volume"
                else "K 線"
            )
            gaps = int(self._data.get("ohlcMissingCount", 0))
            gap_text = f"；OHLC 缺漏 {gaps} 列（保留空白）" if gaps else ""
            reference_gaps = int(self._data.get("referenceGapCount", 0))
            reference_gap_text = (
                f"；{reference_gaps} 日同日本機 TAIEX 有指數資料、個股無行情，"
                "原因未知，非停牌判定且可能漏偵測（圖中留白）"
                if reference_gaps else ""
            )
            reference_indicator_text = _reference_gap_indicator_note(reference_gaps)
            compact_reference_gap_text = (
                f"｜可能缺行情 {reference_gaps} 日；原因未知"
                if reference_gaps else ""
            )
            compact_reference_indicator_text = (
                "｜RSI／MACD 跨圖示缺口接續、不重置"
                if reference_gaps else ""
            )
            compact_gap_text = f"｜OHLC 缺 {gaps} 列留白" if gaps else ""
            full_status = (
                f"本機互動圖表已載入：{mode_text}{gap_text}{reference_gap_text}。台股紅漲綠跌；"
                f"{reference_indicator_text}只作呈現，不代表預測或 PIT 資格。"
            )
            compact_status = (
                f"已載入｜{mode_text}{compact_gap_text}{compact_reference_gap_text}"
                f"{compact_reference_indicator_text}"
            )
            self._set_status(compact_status)
            self.status_label.setToolTip(full_status)
            self.status_label.setAccessibleDescription(full_status)
            if self._pending_visible_range is not None:
                first_date, last_date = self._pending_visible_range
                if first_date in self._visible_dates and last_date in self._visible_dates:
                    self.set_visible_dates(first_date, last_date)
            self.chartReady.emit()
        elif state == "error":
            self._set_status("本機圖表繪製失敗；下方精確價格資料仍可使用。")
            self._report_chart_failure("Lightweight Charts JavaScript 繪製失敗。", serial)
        else:
            self._set_status("無法確認圖表繪製狀態；下方精確價格資料仍可使用。")
            self._report_chart_failure("Lightweight Charts JavaScript 狀態無法確認。", serial)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            self.web_view is not None
            and watched in (self.web_view, self.web_view.focusProxy())
            and event.type() == QEvent.Type.KeyPress
        ):
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
                dates = sorted(self._visible_dates)
                current = self._selected_index if self._selected_index >= 0 else len(dates) - 1
                if key == Qt.Key.Key_Home:
                    current = 0
                elif key == Qt.Key.Key_End:
                    current = len(dates) - 1
                else:
                    current += -1 if key == Qt.Key.Key_Left else 1
                if dates:
                    current = max(0, min(len(dates) - 1, current))
                    self._selected_index = current
                    selected_date = dates[current]
                    if hasattr(self, "_chart_bridge"):
                        self._chart_bridge._last_emitted_date = selected_date
                    self.dateSelected.emit(selected_date)
                    if self.web_view is not None:
                        self.web_view.page().runJavaScript(
                            f"window.baldrSelectDate({json.dumps(selected_date)})"
                        )
                event.accept()
                return True
            if key == Qt.Key.Key_Escape:
                self._selected_index = -1
                if self.web_view is not None:
                    self.web_view.page().runJavaScript("window.baldrClearSelection()")
                event.accept()
                return True
        return super().eventFilter(watched, event)
