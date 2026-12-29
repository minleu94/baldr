import os
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui_qt.views.watchlist.observation_controls import build_observation_controls


def test_observation_controls_start_disabled_and_route_explicit_actions():
    app = QApplication.instance() or QApplication([])
    edit, set_state = MagicMock(), MagicMock()
    parts = build_observation_controls(edit, set_state)
    try:
        assert all(not button.isEnabled() for button in parts._observation_buttons)
        assert "未知" in parts.observation_change_label.text()
        edit.assert_not_called()
        set_state.assert_not_called()
        for button in parts._observation_buttons:
            button.setEnabled(True)
            button.click()
        assert [call.args[0] for call in set_state.call_args_list] == ["pending", "confirmed", "deferred"]
        edit.assert_called_once()
    finally:
        parts.observation_group.close()
        app.processEvents()
