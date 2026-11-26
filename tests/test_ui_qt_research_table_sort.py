from datetime import date
from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem

from ui_qt.models.research_table_sort import ResearchSortItem


def test_unknown_sorts_last_in_both_directions_preserving_rows() -> None:
    app = QApplication.instance() or QApplication([])
    table = QTableWidget(3, 2)
    table.setHorizontalHeaderLabels(("數值", "身份"))
    for row, (value, identity) in enumerate(((Decimal("12.001"), "a"), (None, "missing"), (Decimal("5.002"), "b"))):
        table.setItem(row, 0, ResearchSortItem(str(value), value))
        table.setItem(row, 1, QTableWidgetItem(identity))
    for order, expected in ((Qt.SortOrder.AscendingOrder, ["b", "a", "missing"]),
                            (Qt.SortOrder.DescendingOrder, ["a", "b", "missing"])):
        table.sortItems(0, order)
        assert [table.item(row, 1).text() for row in range(3)] == expected
    table.setSortingEnabled(True)
    table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
    app.processEvents()
    assert [table.item(row, 1).text() for row in range(3)] == ["b", "a", "missing"]
    table.close()


def test_date_sort_keeps_unknown_last() -> None:
    app = QApplication.instance() or QApplication([])
    table = QTableWidget(3, 1)
    for row, value in enumerate((date(2026, 1, 2), None, date(2025, 1, 2))):
        table.setItem(row, 0, ResearchSortItem(str(value), value, column="日期"))
    table.sortItems(0, Qt.SortOrder.DescendingOrder)
    assert [table.item(row, 0).text() for row in range(3)] == ["2026-01-02", "2025-01-02", "None"]
    table.close()


def test_header_clicks_and_repopulation_keep_unknown_last_without_signal_loop() -> None:
    app = QApplication.instance() or QApplication([])
    table = QTableWidget(0, 2)
    table.setHorizontalHeaderLabels(("數值", "身份"))

    def populate(rows):
        table.setSortingEnabled(False)
        table.setRowCount(len(rows))
        for row, (value, identity) in enumerate(rows):
            table.setItem(row, 0, ResearchSortItem(str(value), value))
            table.setItem(row, 1, QTableWidgetItem(identity))
        table.setSortingEnabled(True)
        app.processEvents()

    def identities():
        return [table.item(row, 1).text() for row in range(table.rowCount())]

    populate(((Decimal("1.000000000000000002"), "large"),
              (None, "unknown"), (Decimal("1.000000000000000001"), "small")))
    table.resize(400, 200)
    table.show()
    app.processEvents()
    header = table.horizontalHeader()
    spy = QSignalSpy(header.sortIndicatorChanged)
    for _ in range(2):
        before = spy.count()
        point = header.sectionViewportPosition(0) + header.sectionSize(0) // 2
        from PySide6.QtCore import QPoint
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(point, header.height() // 2))
        app.processEvents()
        assert spy.count() == before + 1
        known = ["small", "large"] if header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder else ["large", "small"]
        assert identities() == known + ["unknown"]

    populate(((None, "missing"), (Decimal("2.000000000000000002"), "high"),
              (Decimal("2.000000000000000001"), "low")))
    before = spy.count()
    table.sortItems(0, Qt.SortOrder.DescendingOrder)
    app.processEvents()
    assert spy.count() - before <= 1
    assert identities() == ["high", "low", "missing"]
    table.close()
