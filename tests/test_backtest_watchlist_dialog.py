import os
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton, QTextEdit, QWidget

from ui_qt.views.backtest.watchlist_dialog import build_watchlist_manager, collect_watchlist_input


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_edit_dialog_keeps_codes_order_and_does_not_drop_duplicates(qapp):
    seen = {}
    class Dialog(QDialog):
        def exec(self):
            seen["title"] = self.windowTitle()
            seen["initial"] = self.findChild(QTextEdit).toPlainText()
            self.findChild(QLineEdit).setText("  我的清單  ")
            self.findChild(QTextEdit).setPlainText("2330, 2317\n 2330 \n0050")
            return QDialog.DialogCode.Accepted
    parent = QWidget()
    try:
        result = collect_watchlist_input(parent, Dialog, MagicMock(), name="舊", codes=["0050"], editing=True)
        assert seen == {"title": "編輯選股清單", "initial": "0050"}
        assert result == ("我的清單", ["2330", "2317", "2330", "0050"])
    finally:
        parent.close()


@pytest.mark.parametrize(("name", "codes", "expected"), [("", "2330", "請輸入清單名稱"), ("清單", " , ", "請輸入至少一個股票代號")])
def test_invalid_watchlist_input_does_not_return_save_payload(qapp, name, codes, expected):
    class Dialog(QDialog):
        def exec(self):
            self.findChild(QLineEdit).setText(name)
            self.findChild(QTextEdit).setPlainText(codes)
            return QDialog.DialogCode.Accepted
    parent, messages = QWidget(), MagicMock()
    try:
        assert collect_watchlist_input(parent, Dialog, messages) is None
        assert messages.warning.call_args.args[2] == expected
    finally:
        parent.close()


def test_manager_registers_list_and_routes_each_button(qapp):
    parent = QWidget()
    registered = []
    create, edit, delete = MagicMock(), MagicMock(), MagicMock()
    dialog = build_watchlist_manager(parent, QDialog, registered.append, create, edit, delete)
    try:
        assert len(registered) == 1
        buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
        buttons["新增"].click()
        buttons["編輯"].click()
        buttons["刪除"].click()
        create.assert_called_once_with(dialog)
        edit.assert_called_once_with(dialog)
        delete.assert_called_once_with(dialog)
        buttons["關閉"].click()
        assert dialog.result() == QDialog.DialogCode.Accepted
    finally:
        dialog.close()
        parent.close()
