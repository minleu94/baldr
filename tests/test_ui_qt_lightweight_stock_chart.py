from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import os
import time
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

import pytest

from app_module.stock_research_chart_markers import StockChartMarkerDTO, StockChartMarkerKind
from app_module.stock_research_chart_payload import (
    StockChartPayloadDTO,
    StockChartTechnicalLineDTO,
    StockChartTechnicalPointDTO,
)
from app_module.stock_research_report_dtos import StockPricePointDTO
from ui_qt.stock_research_chart_indicators import derive_display_indicators
from ui_qt.widgets.lightweight_stock_chart import (
    _build_chart_data,
    _reference_gap_indicator_note,
)


ROOT = Path(__file__).resolve().parents[1]


def _point(day: date, close: Decimal | None, *, complete: bool = True) -> StockPricePointDTO:
    return StockPricePointDTO(
        data_date=day.isoformat(),
        open_price=close if complete else None,
        high_price=close if complete else None,
        low_price=close if complete else None,
        close_price=close,
        volume=1000,
    )


def test_chart_data_uses_decimal_indicator_service_and_preserves_gaps() -> None:
    start = date(2026, 1, 1)
    points = tuple(
        _point(start + timedelta(days=index),
               None if index == 18 else Decimal(100 + index))
        for index in range(40)
    )
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )

    data = _build_chart_data(payload, points, points)

    assert data["rows"][18]["close"] is None
    assert data["rows"][18]["rsi"] is None
    assert data["rows"][19]["rsi"] is None
    assert data["rows"][19]["macd"] is None
    assert data["rows"][39]["rsi"] is not None
    assert data["mode"] == "ohlc_volume"
    assert data["ohlcMissingCount"] == 1


def test_chart_data_includes_only_verified_in_scope_markers_and_technical_lines() -> None:
    day1, day2 = date(2026, 1, 2), date(2026, 1, 5)
    points = (_point(day1, Decimal("100.10")), _point(day2, Decimal("101.20")))
    marker = StockChartMarkerDTO(
        record_id="record-1", kind=StockChartMarkerKind.RECORDED_BUY,
        stock_code="2330", event_date=day2.isoformat(), source_id="paper",
        source_row_hash="a" * 64, account_id="paper-1", account_kind="paper",
        available_at="2026-01-05T13:30:00+08:00", source_context=(("scope", "report"),),
    )
    future_marker = StockChartMarkerDTO(
        record_id="record-2", kind=StockChartMarkerKind.RECORDED_SELL,
        stock_code="2330", event_date="2026-01-06", source_id="paper",
        source_row_hash="b" * 64, account_id="paper-1", account_kind="paper",
        available_at="2026-01-06T13:30:00+08:00", source_context=(("scope", "report"),),
    )
    line = StockChartTechnicalLineDTO(
        key="MA20", label="MA20",
        points=(
            StockChartTechnicalPointDTO(day1.isoformat(), Decimal("99.90")),
            StockChartTechnicalPointDTO(day2.isoformat(), None),
        ),
    )
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=day2.isoformat(), report_as_of=day2.isoformat(),
        price_points=points, technical_lines=(line,),
        verified_markers=(marker, future_marker),
    )

    data = _build_chart_data(payload, points, points)

    assert data["rows"][0]["close"] == 100.1
    assert data["technicalLines"][0]["values"] == [
        {"time": day1.isoformat(), "value": 99.9},
        {"time": day2.isoformat(), "value": None},
    ]
    assert data["verifiedMarkers"] == [
        {"time": day2.isoformat(), "label": "實際記錄買入", "kind": "recorded_buy"}
    ]


def test_one_complete_ohlc_row_keeps_candles_and_leaves_missing_rows_blank() -> None:
    start = date(2026, 1, 2)
    points = (
        _point(start, Decimal("100.00")),
        _point(start + timedelta(days=1), Decimal("101.00"), complete=False),
        _point(start + timedelta(days=2), Decimal("102.00")),
    )
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )

    data = _build_chart_data(payload, points, points)

    assert data["mode"] == "ohlc_volume"
    assert data["ohlcCompleteCount"] == 2
    assert data["ohlcMissingCount"] == 1
    assert data["rows"][1]["open"] is None
    assert data["rows"][1]["close"] == 101.0


def test_reference_gaps_are_whitespace_and_keep_indicator_dates_aligned() -> None:
    start = date(2026, 1, 1)
    days = (start, start + timedelta(days=2), start + timedelta(days=4))
    points = tuple(_point(day, Decimal(100 + index)) for index, day in enumerate(days))
    line = StockChartTechnicalLineDTO(
        key="MA20", label="MA20",
        points=tuple(StockChartTechnicalPointDTO(day.isoformat(), Decimal(index + 1))
                     for index, day in enumerate(days)),
    )
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=days[-1].isoformat(),
        report_as_of=days[-1].isoformat(), price_points=points, technical_lines=(line,),
    )

    data = _build_chart_data(
        payload, points, points, reference_gap_dates=(
            (start + timedelta(days=1)).isoformat(),
            (start + timedelta(days=3)).isoformat(),
            "not-a-date", days[0].isoformat(), "2026-01-06",
        ),
    )

    assert [row["time"] for row in data["rows"]] == [
        (start + timedelta(days=index)).isoformat() for index in range(5)
    ]
    assert data["referenceGapDates"] == [
        (start + timedelta(days=1)).isoformat(),
        (start + timedelta(days=3)).isoformat(),
    ]
    assert data["referenceGapCount"] == 2
    for index in (1, 3):
        assert all(data["rows"][index][key] is None for key in (
            "open", "high", "low", "close", "volume", "rsi", "macd",
            "signal", "histogram",
        ))
    assert data["technicalLines"][0]["values"] == [
        {"time": row["time"], "value": None if index in (1, 3) else float(index // 2 + 1)}
        for index, row in enumerate(data["rows"])
    ]
    assert data["ohlcMissingCount"] == 0
    assert data["mode"] == "ohlc_volume"
    assert data["hasData"] is True
    assert all(row["close"] is None or row["close"] != 0 for row in data["rows"])


def test_reference_gap_leaves_indicator_hole_but_does_not_reset_close_sequence() -> None:
    start = date(2026, 1, 1)
    gap_day = start + timedelta(days=34)
    observed_days = tuple(
        start + timedelta(days=index)
        for index in range(41)
        if start + timedelta(days=index) != gap_day
    )
    points = tuple(
        _point(day, Decimal(100 + index))
        for index, day in enumerate(observed_days)
    )
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )
    expected = derive_display_indicators(tuple(point.close_price for point in points))

    data = _build_chart_data(
        payload, points, points, reference_gap_dates=(gap_day.isoformat(),)
    )
    rows_by_date = {row["time"]: row for row in data["rows"]}
    after_gap_day = gap_day + timedelta(days=1)
    after_gap_index = next(
        index for index, point in enumerate(points)
        if point.data_date == after_gap_day.isoformat()
    )

    assert all(rows_by_date[gap_day.isoformat()][key] is None for key in (
        "close", "rsi", "macd", "signal", "histogram",
    ))
    assert rows_by_date[after_gap_day.isoformat()]["rsi"] == pytest.approx(
        float(expected.rsi14[after_gap_index])
    )
    assert rows_by_date[after_gap_day.isoformat()]["macd"] == pytest.approx(
        float(expected.macd[after_gap_index])
    )
    assert rows_by_date[after_gap_day.isoformat()]["rsi"] is not None
    assert rows_by_date[after_gap_day.isoformat()]["macd"] is not None


def test_reference_gap_indicator_note_distinguishes_visual_gap_from_reset() -> None:
    assert _reference_gap_indicator_note(0) == ""
    note = _reference_gap_indicator_note(2)
    assert "跨圖示缺口接續" in note
    assert "不插值、不重置" in note
    assert "缺口日期的指標留白" in note


def test_gap_only_timeline_does_not_count_as_price_data_or_ohlc() -> None:
    start = date(2026, 1, 1)
    points = (_point(start, Decimal("100")), _point(start + timedelta(days=2), Decimal("102")))
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )

    data = _build_chart_data(payload, points, points, reference_gap_dates=(
        (start + timedelta(days=1)).isoformat(),
    ))

    assert data["hasData"] is True
    assert data["ohlcCompleteCount"] == 2
    assert data["ohlcMissingCount"] == 0
    assert data["rows"][1]["close"] is None
    assert data["rows"][1]["time"] not in {
        row["time"] for row in data["rows"] if row["close"] is not None
    }


def test_local_html_uses_bundled_v5_3_asset_and_keeps_license_attribution() -> None:
    html = (ROOT / "ui_qt" / "widgets" / "lightweight_stock_chart.html").read_text(
        encoding="utf-8"
    )

    assert '../assets/lightweight-charts.standalone.production.js' in html
    assert 'qrc:///qtwebchannel/qwebchannel.js' in html
    assert "attributionLogo: true" in html
    assert "Powered by TradingView Lightweight Charts" in html
    assert "addSeries(library.CandlestickSeries" in html
    assert "chart.subscribeCrosshairMove" in html
    assert "connect-src 'none'" in html
    assert "window.baldrSetData = (data) => start(data)" in html
    assert "window.__baldrChartState = \"ready\"" in html
    assert 'id="legend" role="group"' in html
    assert "aria-live" not in html
    assert "lastValueVisible: false" in html
    assert "renderLegend(day)" in html
    assert "subscribeVisibleTimeRangeChange" in html
    assert "reportVisibleDateRange" in html
    assert "EMA" not in html and "Wilder" not in html
    module = (ROOT / "ui_qt" / "widgets" / "lightweight_stock_chart.py").read_text(
        encoding="utf-8"
    )
    assert "同日本機 TAIEX 有指數資料" in module
    assert 'data_date not in self._owner._visible_dates' in module
    assert 'point.data_date for point in self._visible_points' in module
    assert "QWebEngineProfile(self)" in module
    assert "interceptRequest" in module
    assert "chartFailed = Signal(str)" in module
    assert ".setHtml(" not in module


def test_interactive_chart_defaults_to_six_months_and_keeps_all_history() -> None:
    from ui_qt.views.stock_research_report_view import StockResearchReportView

    application = QApplication.instance() or QApplication([])
    start = date(2026, 1, 1)
    dates = (start, date(2026, 4, 1), date(2026, 7, 1), date(2026, 10, 1), date(2026, 12, 1))
    points = tuple(_point(day, Decimal(100 + index)) for index, day in enumerate(dates))
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )
    class _Chart(QObject):
        chartReady = Signal()
        visibleDateRangeChanged = Signal(str, str)

        def __init__(self) -> None:
            super().__init__()
            self._visible_dates = frozenset(point.data_date for point in points)
            self._pending_visible_range: tuple[str, str] | None = None

        def set_visible_dates(self, first_date: str, last_date: str) -> None:
            self._pending_visible_range = first_date, last_date

    chart = _Chart()
    container = QWidget()
    layout = QVBoxLayout(container)
    StockResearchReportView._add_interactive_chart_controls(
        container, layout, chart, payload, is_current=lambda: True,
    )
    chart.chartReady.emit()

    six_month_button = container.findChild(QPushButton, "stockResearchInteractiveRange6")
    all_history_button = container.findChild(QPushButton, "stockResearchInteractiveRangeAll")
    assert six_month_button is not None and six_month_button.isChecked()
    assert chart._pending_visible_range == ("2026-07-01", "2026-12-01")
    assert all_history_button is not None and all_history_button.text() == "全部歷史"
    assert "本機資料庫可讀取" in all_history_button.accessibleName()
    assert "可讀取的全部日線" in all_history_button.toolTip()
    all_history_button.click()
    assert all_history_button.isChecked() and not six_month_button.isChecked()
    assert chart._pending_visible_range == ("2026-01-01", "2026-12-01")
    chart.visibleDateRangeChanged.emit("2026-09-01", "2026-12-01")
    assert not any(button.isChecked() for button in container.findChildren(QPushButton))
    chart.visibleDateRangeChanged.emit("2026-07-01", "2026-12-01")
    assert six_month_button.isChecked() and not all_history_button.isChecked()
    container.close()
    application.processEvents()


@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM", "").lower() in {"offscreen", "minimal"},
    reason="WebEngine 真正焦點須在 Windows 視窗模式測試",
)
def test_windows_webengine_keyboard_selects_a_visible_date() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from ui_qt.widgets.lightweight_stock_chart import LightweightStockChartWidget

    application = QApplication.instance() or QApplication([])
    points = tuple(_point(date(2026, 1, 1) + timedelta(days=index), Decimal(100 + index))
                   for index in range(40))
    payload = StockChartPayloadDTO(
        stock_code="2330", cutoff_date=points[-1].data_date,
        report_as_of=points[-1].data_date, price_points=points,
    )
    chart = LightweightStockChartWidget()
    selected: list[str] = []
    chart.dateSelected.connect(selected.append)
    chart.resize(800, 600)
    chart.show()
    chart.set_data(payload)
    deadline = time.monotonic() + 10
    while "已載入" not in chart.status_label.text() and time.monotonic() < deadline:
        application.processEvents()
        QTest.qWait(20)
    assert "已載入" in chart.status_label.text()
    assert chart.web_view is not None
    legend_text: list[str] = []
    chart.web_view.page().runJavaScript(
        "document.getElementById('legend').textContent",
        lambda value: legend_text.append(str(value)),
    )
    deadline = time.monotonic() + 5
    while not legend_text and time.monotonic() < deadline:
        application.processEvents()
        QTest.qWait(20)
    assert legend_text
    assert "日期 2026-02-09" in legend_text[0]
    assert "收 139.00" in legend_text[0]
    assert "RSI" in legend_text[0] and "MACD" in legend_text[0]
    assert "139.000000" not in legend_text[0]
    target = chart.web_view.focusProxy() or chart.web_view
    target.setFocus()
    QTest.keyClick(target, Qt.Key.Key_Left)
    application.processEvents()
    assert selected == [points[-2].data_date]
    chart.close()
    chart.deleteLater()
    application.processEvents()
