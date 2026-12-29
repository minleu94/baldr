import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from ui_qt.views.watchlist.page_header import build_watchlist_header


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_header_keeps_storage_upgrade_explicit_and_routes_controls(qapp):
    parent = QWidget()
    layout = QVBoxLayout(parent)
    toggle, upgrade = MagicMock(), MagicMock()
    parts, drawer_layout = build_watchlist_header(parent, layout, toggle, upgrade, lambda: "來源 → 研究")
    try:
        assert parts.page_title.text() == "自選與名單"
        assert "讀取中" in parts.storage_status_label.text()
        assert parts.page_details_drawer.isHidden()
        assert drawer_layout.count() == 1
        assert "來源 → 研究" in drawer_layout.itemAt(0).widget().text()
        upgrade.assert_not_called()
        parts.page_details_toggle_btn.setChecked(True)
        toggle.assert_called_once_with(True)
        parts.upgrade_storage_btn.click()
        upgrade.assert_called_once()
    finally:
        parent.close()
