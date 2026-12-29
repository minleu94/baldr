import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QTextEdit, QWidget

from ui_qt.views.backtest.promotion_dialog import collect_promotion_details


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_failed_criteria_only_shows_reason_and_cannot_return_version(qapp):
    captured = {}
    class Dialog(QDialog):
        def exec(self):
            captured["inputs"] = self.findChildren(QLineEdit)
            captured["reason"] = self.findChildren(QTextEdit)[0].toPlainText()
            return QDialog.DialogCode.Accepted
    parent = QWidget()
    try:
        result = collect_promotion_details(parent, Dialog, QTextEdit, SimpleNamespace(passed=False, reasons=["樣本不足"]))
        assert result is None
        assert not captured["inputs"]
        assert "未通過" in captured["reason"] and "樣本不足" in captured["reason"]
    finally:
        parent.close()


def test_passing_criteria_returns_only_confirmed_trimmed_values(qapp):
    class Dialog(QDialog):
        def exec(self):
            self.findChild(QLineEdit).setText("  版本甲  ")
            self.findChildren(QTextEdit)[1].setPlainText("  註記  ")
            return QDialog.DialogCode.Accepted
    parent = QWidget()
    try:
        assert collect_promotion_details(parent, Dialog, QTextEdit, SimpleNamespace(passed=True, reasons=["通過"])) == ("版本甲", "註記")
    finally:
        parent.close()
