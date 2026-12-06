"""共用狀態徽章的 Qt 樣式語法回歸。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtWidgets import QApplication

from ui_qt.widgets.status_badge import StatusBadge


def test_status_badge_tones_emit_no_stylesheet_parse_warning() -> None:
    app = QApplication.instance() or QApplication([])
    messages: list[str] = []
    previous_handler = qInstallMessageHandler(
        lambda _kind, _context, message: messages.append(message)
    )
    try:
        for tone in ("neutral", "info", "success", "warning", "error"):
            badge = StatusBadge("狀態", tone=tone)
            badge.show()
            badge.set_tone(tone)
            app.processEvents()
            badge.close()
            badge.deleteLater()
        app.processEvents()
    finally:
        qInstallMessageHandler(previous_handler)

    assert not [message for message in messages if "Could not parse stylesheet" in message]
