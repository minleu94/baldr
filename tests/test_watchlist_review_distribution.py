import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from ui_qt.views.watchlist.review_distribution import build_review_distribution


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_review_distribution_starts_unknown_and_routes_filter_toggles(qapp):
    callback = MagicMock()
    parts = build_review_distribution(callback)
    try:
        assert set(parts.review_filter_buttons) == {"pending", "confirmed", "deferred", "unknown"}
        assert all(label.text() == "—" for label in parts.review_distribution_counts.values())
        assert all(bar.isHidden() for bar in parts.review_distribution_bars.values())
        pending = parts.review_filter_buttons["pending"]
        assert not pending.isEnabled()
        pending.setEnabled(True)
        pending.click()
        pending.click()
        assert [call.args for call in callback.call_args_list] == [("pending",), ("all",)]
        parts.clear_review_filter_btn.setEnabled(True)
        parts.clear_review_filter_btn.click()
        assert callback.call_args.args == ("all",)
    finally:
        parts.review_distribution_group.close()
