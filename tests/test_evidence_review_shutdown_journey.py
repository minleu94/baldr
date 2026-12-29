"""覆盤頁延後啟動的背景讀取與 Main 關閉協調。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_main_close_remains_responsive_during_deferred_status_read(tmp_path: Path) -> None:
    env = os.environ.copy()
    for name in list(env):
        if name.startswith(("FORMAL_", "PAPER_", "FUBON_", "PERSONAL_", "TECHNICAL_", "FINMIND_", "PIT_")):
            env.pop(name)
    env.update({
        "QT_QPA_PLATFORM": "offscreen",
        "DATA_ROOT": str(tmp_path / "data"),
        "OUTPUT_ROOT": str(tmp_path / "output"),
    })
    script = r'''
import socket
import threading
import time

network_attempts = 0
def offline(*args, **kwargs):
    global network_attempts
    network_attempts += 1
    raise OSError("isolated test network disabled")
socket.create_connection = offline
socket.socket.connect = offline

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ui_qt.main import MainWindow
from ui_qt.views.backtest import result_panel

started = threading.Event()
release = threading.Event()
def slow_status_read(self):
    started.set()
    if not release.wait(10):
        raise RuntimeError("test failed to release worker")
    raise RuntimeError("synthetic read failure")
result_panel.ScheduledEvidenceStatusService.load_latest = slow_status_read

app = QApplication.instance() or QApplication([])
window = MainWindow()
timer = QTimer()
ticks = []
timer.setInterval(25)
timer.timeout.connect(lambda: ticks.append(time.monotonic()))
timer.start()
try:
    window.show()
    app.processEvents()
    window.product_shell.activate_route("backtests")
    layout = window._backtest_product_layout_instance
    assert layout.select_result("evidence/今日決策/排程狀態")
    deadline = time.monotonic() + 5
    while not started.is_set() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert started.is_set(), "deferred status worker did not start"
    assert window.isVisible()
    window.close()
    assert window.isVisible(), "window closed while the status worker was still blocked"
    before = len(ticks)
    QTest.qWait(350)
    assert len(ticks) >= before + 3, "Qt event loop stopped during shutdown"
    assert window.isVisible(), "window closed before the worker was released"
    release.set()
    deadline = time.monotonic() + 8
    while window.isVisible() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not window.isVisible(), "window did not close after worker completion"
    assert network_attempts == 0, "shutdown journey attempted network access"
finally:
    release.set()
    timer.stop()
    if window.isVisible():
        window.close()
        QTest.qWait(500)
'''
    result = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-6000:] + "\n" + result.stderr[-6000:]
