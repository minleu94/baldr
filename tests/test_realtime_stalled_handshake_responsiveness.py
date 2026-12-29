"""Qt remains responsive while a simulated realtime handshake is stalled."""
import threading
import time

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from app_module.realtime_market import RealtimeMarketService
from tests.test_ui_qt_realtime_market import _Chart, _IndexRef
from ui_qt.views.realtime_market_view import RealtimeMarketView


def test_stalled_handshake_does_not_block_ui_or_shutdown(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart', _Chart)
    entered = threading.Event()
    release = threading.Event()

    def stalled_session():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('synthetic handshake stalled')
        raise TimeoutError('synthetic handshake released')

    market = RealtimeMarketService(session_factory=stalled_session)
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    timer = QTimer()
    ticks = []
    timer.setInterval(30)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    try:
        view.show_stock('2330')
        assert entered.wait(2), 'synthetic handshake did not start'
        assert market.snapshot().status == 'connecting'
        loop = QEventLoop()
        timer.start()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        timer.stop()
        assert len(ticks) >= 5
        gaps = [later - earlier for earlier, later in zip(ticks, ticks[1:])]
        assert max(gaps) < 2.0
        started = time.monotonic()
        view.shutdown()
        shutdown_seconds = time.monotonic() - started
        assert shutdown_seconds < 1.0
        print(f'synthetic_ticks={len(ticks)} max_gap_s={max(gaps):.6f} shutdown_s={shutdown_seconds:.6f}')
    finally:
        timer.stop()
        view.shutdown()
        view.close()
        release.set()
        thread = market._thread
        if thread is not None:
            thread.join(timeout=3)
            assert not thread.is_alive()
        app.processEvents()
