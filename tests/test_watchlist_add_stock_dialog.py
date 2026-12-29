import os
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QWidget

from ui_qt.views.watchlist.add_stock_dialog import build_add_stock_dialog
from ui_qt.views import watchlist_view as module


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_add_stock_dialog_returns_user_inputs_only_after_confirmation(qapp):
    parent = QWidget()
    dialog, code, name, notes = build_add_stock_dialog(parent, QDialog)
    try:
        code.setText("2330")
        name.setText("台積電")
        notes.setPlainText("觀察")
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert (code.text(), name.text(), notes.toPlainText()) == ("2330", "台積電", "觀察")
    finally:
        dialog.close()
        parent.close()


def test_add_stock_refuses_when_group_changes_while_dialog_is_open(monkeypatch):
    service = MagicMock()
    host = SimpleNamespace(
        _group_is_available=lambda: True, _active_watchlist_id="original",
        _set_status_label=MagicMock(), watchlist_service=service,
    )
    dialog = MagicMock()
    def open_dialog():
        host._active_watchlist_id = "other"
        return QDialog.Accepted
    dialog.exec.side_effect = open_dialog
    monkeypatch.setattr(module, "build_add_stock_dialog", lambda *_args: (dialog, MagicMock(), MagicMock(), MagicMock()))
    module.WatchlistView._show_add_dialog(host)
    service.get_stocks.assert_not_called()
    service.add_stocks.assert_not_called()
    assert "組別已變更" in host._set_status_label.call_args.args[0]
