"""抽屜只借用原控件並能在切換時歸還。"""

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QTableView, QVBoxLayout, QWidget
from shiboken6 import isValid

from ui_qt.widgets.screener_drawer import ScreenerDrawer


def test_drawer_is_exclusive_and_restores_original_condition_widget() -> None:
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    conditions = QLineEdit("原條件")
    layout.addWidget(conditions, 3, Qt.AlignmentFlag.AlignRight)
    drawer = ScreenerDrawer(host)
    assert drawer.borrow_control(conditions)
    drawer.open_panel("conditions")
    assert drawer.active_page == "conditions"
    assert layout.indexOf(conditions) == -1
    conditions.setText("已編輯")
    drawer.open_panel("funnel")
    assert drawer.active_page == "funnel"
    assert layout.indexOf(conditions) == 0
    assert conditions.parentWidget() is host
    assert conditions.text() == "已編輯"
    assert layout.stretch(0) == 3
    assert layout.itemAt(0).alignment() & Qt.AlignmentFlag.AlignRight
    drawer.open_panel("funnel")
    assert drawer.active_page == ""
    assert drawer.isHidden()
    host.close()
    app.processEvents()


def test_drawer_can_close_when_original_control_owner_was_destroyed() -> None:
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    owner = QWidget(host)
    layout = QVBoxLayout(owner)
    conditions = QLineEdit()
    layout.addWidget(conditions)
    drawer = ScreenerDrawer(host)
    assert drawer.borrow_control(conditions)
    drawer.open_panel("conditions")
    owner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(owner)
    drawer.close_panel()
    assert drawer.active_page == ""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(conditions)
    host.close()
    app.processEvents()


def test_drawer_refuses_to_borrow_unowned_widget() -> None:
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    drawer = ScreenerDrawer(host)
    unrelated = QLineEdit()
    assert not drawer.borrow_control(unrelated)
    assert unrelated.parentWidget() is None
    host.close()
    unrelated.close()
    app.processEvents()


def test_borrowing_visible_controls_does_not_move_results() -> None:
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    layout = QVBoxLayout(host)
    controls = QLineEdit("原條件")
    table = QTableView()
    layout.addWidget(controls)
    layout.addWidget(table, 1)
    drawer = ScreenerDrawer(host)
    host.resize(600, 500)
    host.show()
    app.processEvents()
    original = table.geometry()
    assert drawer.borrow_control(controls)
    drawer.open_panel("conditions")
    app.processEvents()
    assert table.geometry() == original
    drawer.close_panel()
    app.processEvents()
    assert table.geometry() == original
    host.close()
