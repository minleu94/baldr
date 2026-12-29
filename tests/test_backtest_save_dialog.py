import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QTextEdit, QWidget

from ui_qt.views.backtest.save_dialog import build_save_dialog


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_save_dialog_preserves_input_and_button_behavior(qapp):
    parent = QWidget()
    dialog, name, notes = build_save_dialog(
        parent, QDialog, QTextEdit, "保存回測結果", "2330_example", 280
    )
    assert dialog.windowTitle() == "保存回測結果"
    assert dialog.minimumWidth() == 280
    assert name.text() == "2330_example"
    assert notes.maximumHeight() == 100
    notes.setPlainText("研究備註")
    buttons = dialog.findChild(QDialogButtonBox)
    buttons.button(QDialogButtonBox.StandardButton.Ok).click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert notes.toPlainText() == "研究備註"
    dialog.close()
    parent.close()
