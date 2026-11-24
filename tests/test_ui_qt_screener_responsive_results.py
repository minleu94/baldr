"""來源結果在可用寬度改變時保留同一份名單與詳情。"""

from PySide6.QtWidgets import QApplication, QTableWidget, QWidget

from ui_qt.widgets.screener_responsive_results import ScreenerResponsiveResults


def test_detail_changes_between_side_panel_and_page_without_rebuilding_list() -> None:
    app = QApplication.instance() or QApplication([])
    results = ScreenerResponsiveResults()
    table = QTableWidget(30, 1)
    detail = QWidget()
    results.addWidget(table)
    results.addWidget(detail)
    results.resize(1100, 400)
    results.show()
    app.processEvents()
    table.selectRow(16)
    table.verticalScrollBar().setValue(10)
    position = table.verticalScrollBar().value()
    results.setCurrentIndex(1)
    app.processEvents()
    assert table.isVisible() and detail.isVisible()
    results.resize(600, 400)
    app.processEvents()
    assert table.isHidden() and detail.isVisible()
    results.setCurrentIndex(0)
    app.processEvents()
    assert table.isVisible() and detail.isHidden()
    assert table.currentRow() == 16
    assert table.verticalScrollBar().value() == position
    results.close()
    app.processEvents()
