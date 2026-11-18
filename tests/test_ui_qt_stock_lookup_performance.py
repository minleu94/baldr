"""一般查股名稱與按需讀取大型 H20 保存來源的回歸。"""
from types import SimpleNamespace
import threading

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QStackedWidget, QWidget

from app_module.stock_search_directory import StockSearchEntry
from ui_qt.main import MainWindow
from ui_qt.views.stock_lookup_landing import StockLookupLanding
from ui_qt.views.stock_research_report_view import StockResearchReportView
from tests.test_ui_qt_stock_research_report import _app


def test_watchlist_uses_unambiguous_cached_name_without_reading_prices():
    _app()
    landing = StockLookupLanding()
    source = {'stock_code': '2330', 'stock_name': '2330'}
    host = SimpleNamespace(
        stock_lookup_landing=landing,
        watchlist_service=SimpleNamespace(get_stocks=lambda: [source]),
        product_shell=SimpleNamespace(_stock_directory_entries=(
            StockSearchEntry('2330', '台積電', '上市'),
        )),
    )
    MainWindow._refresh_stock_lookup_watchlist(host)
    assert landing._watchlist_buttons_layout.itemAt(0).widget().text() == '2330 台積電'
    assert source['stock_name'] == '2330'

    host.product_shell._stock_directory_entries = ()
    MainWindow._refresh_stock_lookup_watchlist(host)
    assert landing._watchlist_buttons_layout.itemAt(0).widget().text() == '2330'
    landing.record_recent_query('2330', '台積電')
    MainWindow._refresh_stock_lookup_watchlist(host)
    assert landing._watchlist_buttons_layout.itemAt(0).widget().text() == '2330 台積電'
    landing.close()


def test_general_report_does_not_start_h20_copy_until_requested():
    _app()
    report = SimpleNamespace(stock_code='2330')
    view = StockResearchReportView(SimpleNamespace())
    view._loaded_report = report
    view._active_code = '2330'
    view._request_id = 3
    view._completed_report_request_id = 3
    view._loaded_request_context = SimpleNamespace(source_kind='explicit_latest_stock_research')
    calls = []
    host = SimpleNamespace(
        stock_research_workspace=SimpleNamespace(report_view=view),
        _load_personal_h20_product=calls.append,
    )
    MainWindow._offer_personal_h20_product(host, report)
    assert calls == []
    assert '尚未核驗' in view.personal_h20_label.text()
    view.personalH20Requested.connect(calls.append)
    view.personal_h20_load_button.setEnabled(True)
    view.personal_h20_load_button.click()
    assert calls == [report]
    view._completed_report_request_id = None
    view.personal_h20_load_button.click()
    assert calls == [report]
    view.close()


def test_saved_h20_context_preserves_existing_evidence_path():
    calls = []
    report = object()
    view = SimpleNamespace(
        _loaded_request_context=SimpleNamespace(source_kind='personal_h20_saved_cohort'),
        _loaded_report=report,
    )
    host = SimpleNamespace(
        stock_research_workspace=SimpleNamespace(report_view=view),
        _load_personal_h20_product=calls.append,
    )
    MainWindow._offer_personal_h20_product(host, report)
    assert calls == [report]


def test_page_switch_remains_responsive_while_report_reader_waits():
    app = _app()
    started = threading.Event()
    release = threading.Event()

    class SlowService:
        def read_report(self, stock_code, *, context=None, cancel_callback=None):
            started.set()
            release.wait(5)
            raise ValueError('isolated reader stopped')

    view = StockResearchReportView(SlowService())
    stack = QStackedWidget()
    stack.addWidget(view)
    other = QWidget()
    stack.addWidget(other)
    view._load_stock('2330')
    assert started.wait(2)
    loop = QEventLoop()
    QTimer.singleShot(0, lambda: (stack.setCurrentWidget(other), loop.quit()))
    QTimer.singleShot(1500, loop.quit)
    loop.exec()
    assert stack.currentWidget() is other
    release.set()
    deadline = QEventLoop()
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: deadline.quit() if not view.is_busy() else None)
    timer.start()
    QTimer.singleShot(2000, deadline.quit)
    deadline.exec()
    timer.stop()
    app.processEvents()
    assert not view.is_busy()
    stack.close()
