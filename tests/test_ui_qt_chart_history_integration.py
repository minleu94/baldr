from dataclasses import replace
import os
from threading import Event
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QLabel, QPushButton, QTableView

from app_module.research_session import ResearchStockContextDTO
from tests.test_stock_chart_history_projection import CURRENT, _fixture
from app_module.stock_chart_history_projection import project_current_chart_history
from app_module.stock_chart_history_service import stock_chart_comparison_index_identity_sha256
import ui_qt.views.stock_research_report_view as report_module


def _app():
    return QApplication.instance() or QApplication([])


def _wait(predicate, timeout=8.0):
    application = _app()
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        application.processEvents()
        QTest.qWait(10)
    assert predicate()


def _view(report, database):
    context = ResearchStockContextDTO(stock_code="2330", **CURRENT)
    view = report_module.StockResearchReportView(SimpleNamespace(config=SimpleNamespace(db_file=database)))
    view._active_code = "2330"
    view.context = context
    view._loaded_request_context = context
    view._loaded_context_identity = view._context_identity(context, "2330")
    view._loaded_report = report
    return view


def test_chart_history_worker_uses_same_extended_rows_for_chart_and_table(tmp_path, monkeypatch):
    _app()
    report, history, cutoff = _fixture(tmp_path)

    class Reader:
        def __init__(self, _path):
            pass

        def read_history(self, *_args, **_kwargs):
            return history

    monkeypatch.setattr(report_module, "StockChartHistoryReadService", Reader)
    view = _view(report, tmp_path / "market.sqlite")
    view._render_price(report)
    # 短週期沿用原報告，使用者切至 ALL 後才需載入延伸歷史。
    assert view._chart_history_projection is None
    view.findChild(QPushButton, "stockResearchPriceWindow_ALL").click()
    _wait(lambda: view._chart_history_projection is not None and not view.is_busy())
    table = view.findChild(QTableView, "stockResearchPriceHistoryTable")
    assert table is not None and table.model().rowCount() == len(history.points)
    assert view._chart_widget is not None
    chart_points = (view._chart_widget._visible_points
                    if isinstance(view._chart_widget, report_module.LightweightStockChartWidget)
                    else view._chart_widget._points)
    assert len(chart_points) == len(history.points)
    notice = view.findChild(QLabel, "stockResearchExtendedChartStatus")
    assert notice is not None and "來源品質與可得時間未知" in notice.text()
    assert "指標前置歷史 100 筆" in notice.text()
    calendar_notice = view.findChild(QLabel, "stockResearchChartCalendarLimit")
    assert calendar_notice is not None and "折線可能跨過" in calendar_notice.text()
    status_summary = view.findChild(QLabel, "stockResearchChartStatusSummary")
    details = view.findChild(QFrame, "stockResearchChartLimitDetails")
    assert status_summary is not None and "無法完整對照可能缺行情日" in status_summary.text()
    assert details is not None and details.is_collapsed()
    assert len(report.price_points) == 3
    view.close()


def test_chart_history_worker_ignores_result_after_switching_stock(tmp_path, monkeypatch):
    _app()
    report, history, cutoff = _fixture(tmp_path)
    started, release = Event(), Event()

    class Reader:
        def __init__(self, _path):
            pass

        def read_history(self, *_args, **_kwargs):
            started.set()
            if not release.wait(5):
                raise RuntimeError("test did not release worker")
            return history

    monkeypatch.setattr(report_module, "StockChartHistoryReadService", Reader)
    view = _view(report, tmp_path / "market.sqlite")
    view._start_chart_history_read(report, cutoff)
    assert started.wait(5)
    view._request_id += 1
    view._active_code = "2317"
    view._loaded_report = replace(report, stock_code="2317")
    release.set()
    _wait(lambda: not view.is_busy())
    assert view._chart_history_projection is None
    assert view._loaded_report.stock_code == "2317"
    view.close()


def test_saved_source_never_starts_current_database_history(tmp_path, monkeypatch):
    _app()
    report, _history, cutoff = _fixture(tmp_path)
    saved = replace(report, research_context={"source_kind": "recommendation", "result_id": "saved"})
    view = _view(saved, tmp_path / "market.sqlite")
    monkeypatch.setattr(report_module, "StockChartHistoryReadService", lambda *_: (_ for _ in ()).throw(AssertionError("讀取保存來源")))
    view._start_chart_history_read(saved, cutoff)
    assert view._chart_history_worker is None
    assert view._chart_history_projection is None
    view.close()


def test_gap_notice_and_fallback_do_not_add_price_rows(tmp_path, monkeypatch):
    _app()
    report, history, cutoff = _fixture(tmp_path)
    gap = history.points[2].data_date
    prices = (*history.points[:2], *history.points[3:])
    observed = (gap, prices[-1].data_date)
    identity = stock_chart_comparison_index_identity_sha256(
        "observed", observed, (gap,), prices[0].data_date, prices[-1].data_date,
    )
    history = replace(history, points=prices, comparison_index_status="observed",
                      comparison_index_dates=observed, comparison_gap_dates=(gap,),
                      comparison_index_identity_sha256=identity)
    projection = project_current_chart_history(report, history, scope=CURRENT,
                                                saved_projection_snapshot=False, cutoff_date=cutoff)
    view = _view(report, tmp_path / "market.sqlite")
    view._chart_history_projection = projection
    view._chart_history_request_id = view._request_id
    monkeypatch.setattr(view, "_start_chart_history_read", lambda *_: None)
    view._render_price(report)
    label = view.findChild(QLabel, "stockResearchChartCalendarLimit")
    assert label is not None and gap in label.text() and "非停牌判定" in label.text()
    assert view.findChild(QTableView, "stockResearchPriceHistoryTable").model().rowCount() == len(prices)
    if isinstance(view._chart_widget, report_module.StockPriceChartWidget):
        assert any("原生替代圖無法標示" in item.text() for item in view.findChildren(QLabel))
    else:
        assert view._chart_widget._data["referenceGapDates"] == [gap]
        assert gap not in view._chart_widget._visible_dates
        _wait(lambda: "已載入" in view._chart_widget.status_label.text())
        assert "可能缺行情 1 日；原因未知" in view._chart_widget.status_label.text()
        assert "同日本機 TAIEX" in view._chart_widget.status_label.toolTip()
        assert "可能漏偵測" in view._chart_widget.status_label.accessibleDescription()
        observed_modal = []

        def inspect_gap_dialog():
            dialog = view.findChild(QDialog, "stockResearchExpandedChartWindow")
            if dialog is None:
                observed_modal.append(False)
                return
            chart = dialog.findChild(report_module.LightweightStockChartWidget)
            observed_modal.append(chart is not None and chart._data["referenceGapDates"] == [gap]
                                  and any(gap in item.text() for item in dialog.findChildren(QLabel)))
            dialog.accept()

        QTimer.singleShot(100, inspect_gap_dialog)
        view.findChild(QPushButton, "stockResearchExpandInteractiveChart").click()
        assert observed_modal == [True]
    view.close()


@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM", "").lower() in {"offscreen", "minimal"},
    reason="放大圖表需在 Windows 視窗與 WebEngine 下驗證",
)
def test_expanded_chart_displays_same_data_and_closes_on_context_change(tmp_path):
    application = _app()
    report, _history, _cutoff = _fixture(tmp_path)
    view = _view(report, tmp_path / "market.sqlite")
    view._chart_history_request_id = view._request_id
    view.resize(1280, 800)
    view.show()
    view.tabs.setCurrentIndex(1)
    original = view._chart_widget
    assert isinstance(original, report_module.StockPriceChartWidget)
    assert original._points
    view.tabs.setCurrentIndex(3)
    view.tabs.setCurrentIndex(1)
    application.processEvents()
    assert view._chart_widget is original
    assert not view.findChildren(report_module.LightweightStockChartWidget)
    button = view.findChild(QPushButton, "stockResearchExpandInteractiveChart")
    assert button is not None
    observed = []
    attempts = [0]

    def inspect_dialog():
        dialog = view.findChild(QDialog, "stockResearchExpandedChartWindow")
        if dialog is None:
            observed.append("missing-dialog")
            return
        chart = dialog.findChild(report_module.LightweightStockChartWidget)
        if chart is not None and "已載入" in chart.status_label.text():
            maximized = dialog.isMaximized()
            dialog.showNormal()
            dialog.resize(1280, 800)
            application.processEvents()
            observed.append((
                maximized, chart.height(), len(chart._visible_points),
                chart.geometry().bottom() <= dialog.contentsRect().bottom(),
                dialog.width(), dialog.height(),
                any("折線可能跨過" in label.text() for label in dialog.findChildren(QLabel)),
            ))
            close = dialog.findChild(QPushButton, "stockResearchCloseExpandedChart")
            if close is not None:
                close.click()
            else:
                dialog.reject()
            return
        attempts[0] += 1
        if attempts[0] >= 100:
            observed.append("chart-timeout")
            dialog.reject()
        else:
            QTimer.singleShot(50, inspect_dialog)

    QTimer.singleShot(50, inspect_dialog)
    button.click()
    assert len(observed) == 1 and isinstance(observed[0], tuple)
    assert observed[0][0] is True and observed[0][1] >= 360
    assert observed[0][2] == len(report.price_points)
    assert observed[0][3] is True
    assert observed[0][4:6] == (1280, 800)
    assert observed[0][6] is True

    previous_request = view._request_id
    QTimer.singleShot(50, lambda: setattr(view, "_request_id", view._request_id + 1))
    timeout = QTimer(view)
    timeout.setSingleShot(True)
    timeout.timeout.connect(lambda: [dialog.reject() for dialog in view.findChildren(QDialog, "stockResearchExpandedChartWindow")])
    timeout.start(3000)
    button.click()
    timeout.stop()
    assert view._request_id == previous_request + 1
    view.close()
    application.processEvents()
