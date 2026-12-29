import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from ui_qt.views.watchlist.preview_card import build_selected_stock_preview_card


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_preview_card_keeps_missing_saved_data_explicit_and_routes_action(qapp):
    open_research = MagicMock()
    card, parts = build_selected_stock_preview_card(None, open_research)
    try:
        assert parts.current_stock_preview is None
        assert parts._current_stock_preview_code == ""
        assert "未知" in parts.preview_change_label.text()
        assert "未知" in parts.preview_date_label.text()
        assert "非 0" in parts.preview_fact_saved_price.text()
        assert not parts.preview_open_research_btn.isEnabled()
        parts.preview_open_research_btn.setEnabled(True)
        parts.preview_open_research_btn.click()
        open_research.assert_called_once()
    finally:
        card.close()
