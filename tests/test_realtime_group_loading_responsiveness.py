"""Realtime group reads must not block the UI or publish stale results."""
import threading
import time

from PySide6.QtCore import QEventLoop, QThread, QTimer
from PySide6.QtWidgets import QApplication

from tests.test_ui_qt_realtime_market import _Chart, _IndexRef, _Market
from ui_qt.views.realtime_market_view import RealtimeMarketView


def _wait(app, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert predicate()


def test_slow_group_read_keeps_ui_responsive_and_shutdown_drains(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart', _Chart)
    entered, release = threading.Event(), threading.Event()

    class Service:
        def list_watchlists(self):
            entered.set()
            assert release.wait(5)
            return [{'watchlist_id': 'default', 'name': 'test'}]
        def get_stocks(self):
            return []

    view = RealtimeMarketView(Service(), market_service=_Market(), index_service=_IndexRef())
    timer = QTimer()
    ticks = []
    timer.setInterval(30)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    try:
        start = time.monotonic()
        view.show_watchlist()
        assert time.monotonic() - start < 1
        assert entered.wait(2)
        assert not view.group_combo.isEnabled()
        assert not view._groups_readable
        loop = QEventLoop()
        timer.start()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        timer.stop()
        assert len(ticks) >= 5
        assert max(b-a for a, b in zip(ticks, ticks[1:])) < 2
        start = time.monotonic()
        view.shutdown()
        assert time.monotonic() - start < 1
        release.set()
        _wait(app, lambda: view._group_worker is None and view._worker is None)
        assert not view._groups_readable
    finally:
        release.set()
        timer.stop()
        view.shutdown()
        _wait(app, lambda: view._group_worker is None and view._worker is None)
        view.close()
        app.processEvents()


def test_group_reload_coalesces_and_discards_stale_results(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart', _Chart)
    first_entered, second_entered = threading.Event(), threading.Event()
    release_first, release_second = threading.Event(), threading.Event()

    class Service:
        calls = 0
        def list_watchlists(self):
            self.calls += 1
            if self.calls == 1:
                first_entered.set()
                assert release_first.wait(5)
                return [{'watchlist_id': 'stale', 'name': 'stale'}]
            second_entered.set()
            assert release_second.wait(5)
            return [{'watchlist_id': 'fresh', 'name': 'fresh'}]

    service = Service()
    view = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    applied_on_ui_thread = []
    original_apply = view._apply_groups

    def record_apply(groups):
        applied_on_ui_thread.append(QThread.currentThread() == app.thread())
        original_apply(groups)

    monkeypatch.setattr(view, '_apply_groups', record_apply)
    try:
        view._reload_groups()
        assert first_entered.wait(2)
        view._change_source(1)
        view._change_source(0)
        assert '正在讀取自選組別' in view.source_note.text()
        view._reload_groups()
        view._reload_groups()
        release_first.set()
        _wait(app, second_entered.is_set)
        assert view.group_combo.findData('stale') == -1
        assert not view._groups_readable
        release_second.set()
        _wait(app, lambda: view._group_worker is None)
        assert service.calls == 2
        assert view._groups_readable
        assert view.group_combo.findData('fresh') >= 0
        assert view.group_combo.findData('stale') == -1
        assert applied_on_ui_thread == [True]
    finally:
        release_first.set()
        release_second.set()
        view.shutdown()
        _wait(app, lambda: view._group_worker is None)
        view.close()
        app.processEvents()


def test_group_read_error_keeps_mutations_disabled_until_retry(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart', _Chart)

    class Service:
        calls = 0
        def list_watchlists(self):
            self.calls += 1
            if self.calls == 1:
                raise OSError('synthetic read failure')
            return [{'watchlist_id': 'default', 'name': 'restored'}]
        def add_stocks(self, *_args, **_kwargs):
            raise AssertionError('no mutations expected')

    service = Service()
    view = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    try:
        view._reload_groups()
        _wait(app, lambda: view._group_worker is None)
        assert not view._groups_readable
        assert not view.group_combo.isEnabled()
        assert not view.add_watch_button.isEnabled()
        assert '無法讀取自選組別' in view.status.text()
        view._receive_watchlist([])
        assert '無法讀取自選組別' in view.source_note.text()
        view._change_source(1)
        view._change_source(0)
        assert '無法讀取自選組別' in view.source_note.text()
        view.refresh_button.click()
        _wait(app, lambda: view._group_worker is None)
        assert view._groups_readable
        assert view.group_combo.findData('default') >= 0
        assert view.add_watch_button.isEnabled()
        assert view.source_note.text() == '自選組別與即時行情'
        assert '無法讀取自選組別' not in view.status.text()
    finally:
        view.shutdown()
        _wait(app, lambda: view._group_worker is None)
        view.close()
        app.processEvents()


def test_real_service_refresh_does_not_publish_stale_group_snapshot(monkeypatch, tmp_path):
    from tests.test_ui_qt_watchlist_groups import _service

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart', _Chart)
    service = _service(tmp_path)
    service.add_stocks([{'stock_code': '2330', 'stock_name': 'synthetic default'}])
    original_list = service.list_watchlists
    entered, release = threading.Event(), threading.Event()
    calls = []

    def delayed_list():
        snapshot = original_list()
        calls.append(tuple(row['watchlist_id'] for row in snapshot))
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
        return snapshot

    monkeypatch.setattr(service, 'list_watchlists', delayed_list)
    view = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    try:
        view._reload_groups()
        assert entered.wait(2)
        new_group = service.create_watchlist('synthetic new group')
        service.add_stocks([{'stock_code': '2454', 'stock_name': 'synthetic new'}], watchlist_id=new_group)
        view._reload_groups()
        release.set()
        _wait(app, lambda: view._group_worker is None)
        assert len(calls) == 2
        assert new_group not in calls[0] and new_group in calls[1]
        assert view.group_combo.findData(new_group) >= 0
        assert view._known_group_ids == {'default', new_group}
        assert [row['stock_code'] for row in service.get_stocks()] == ['2330']
        assert [row['stock_code'] for row in service.get_stocks(watchlist_id=new_group)] == ['2454']
    finally:
        release.set()
        view.shutdown()
        _wait(app, lambda: view._group_worker is None)
        view.close()
        app.processEvents()


def test_main_window_waits_for_slow_group_read_without_freezing(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys

    env = os.environ.copy()
    for name in list(env):
        if name.startswith(('FORMAL_', 'PAPER_', 'FUBON_', 'PERSONAL_', 'TECHNICAL_', 'FINMIND_', 'PIT_')):
            env.pop(name)
    env.update({'QT_QPA_PLATFORM': 'offscreen', 'DATA_ROOT': str(tmp_path / 'data'), 'OUTPUT_ROOT': str(tmp_path / 'output')})
    script = r'''
import socket
import threading
import time

def offline(*args, **kwargs):
    raise OSError('isolated test network disabled')
socket.create_connection = offline
socket.socket.connect = offline
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tests.test_ui_qt_realtime_market import _Chart, _IndexRef, _Market
import ui_qt.widgets.realtime_minute_chart as chart
from ui_qt.main import MainWindow
chart.RealtimeMinuteChart = _Chart
app = QApplication.instance() or QApplication([])
window = MainWindow()
view = window.realtime_market_view
view.market_service = _Market()
view.index_service = _IndexRef()
started, release = threading.Event(), threading.Event()
def slow_groups():
    started.set()
    if not release.wait(10):
        raise RuntimeError('synthetic group read was not released')
    return [{'watchlist_id': 'default', 'name': 'synthetic'}]
view.watchlist_service.list_watchlists = slow_groups
timer = QTimer()
ticks = []
timer.setInterval(25)
timer.timeout.connect(lambda: ticks.append(time.monotonic()))
timer.start()
try:
    window.show()
    app.processEvents()
    view.show_watchlist()
    deadline = time.monotonic() + 5
    while not started.is_set() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert started.is_set()
    window.close()
    assert window.isVisible(), 'window closed while group worker was running'
    before = len(ticks)
    QTest.qWait(350)
    assert len(ticks) >= before + 3, 'Qt event loop stopped during shutdown'
    assert window.isVisible()
    release.set()
    deadline = time.monotonic() + 8
    while window.isVisible() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not window.isVisible(), 'window did not close after group read completed'
finally:
    release.set()
    timer.stop()
    if window.isVisible():
        window.close()
        QTest.qWait(500)
'''
    result = subprocess.run(
        [sys.executable, '-c', script], env=env, cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45, check=False,
    )
    assert result.returncode == 0, result.stdout[-6000:] + '\n' + result.stderr[-6000:]
