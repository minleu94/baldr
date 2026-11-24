"""組合導覽的寬窄切換與使用者動作。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui_qt.widgets.screener_lens_rail import ScreenerLensItem, ScreenerLensRail


def test_lens_rail_refresh_does_not_trigger_choice_and_compact_keeps_selection() -> None:
    app = QApplication.instance() or QApplication([])
    rail = ScreenerLensRail()
    requested: list[str] = []
    rail.lens_requested.connect(requested.append)
    items = (
        ScreenerLensItem("all", "★ 綜合名單", "尚未計算", enabled=False),
        ScreenerLensItem("ma", "均線", "符合 3 檔"),
        ScreenerLensItem("kd", "KD", "尚未查詢"),
    )
    rail.set_items(items, "ma")
    assert rail.list_widget.currentRow() == 1
    assert rail.combo.currentData() == "ma"
    assert requested == []
    rail.set_compact(True)
    assert rail.stack.currentWidget() is rail.combo
    assert rail.stack.maximumHeight() <= max(30, rail.combo.sizeHint().height())
    assert rail.sizeHint().height() <= rail.combo.sizeHint().height() + 15
    assert rail.combo.currentData() == "ma"
    rail.combo.setCurrentIndex(2)
    assert requested == ["kd"]
    rail.set_items(items, "kd")
    assert rail.list_widget.currentRow() == 2
    assert not (rail.list_widget.item(0).flags() & Qt.ItemFlag.ItemIsEnabled)
    rail.set_compact(False)
    assert rail.stack.currentWidget() is rail.list_widget
    assert rail.stack.maximumHeight() == 16777215
    assert rail.current_key == "kd"
    assert requested == ["kd"]
    rail.close()
    app.processEvents()


def test_custom_action_is_separate_from_lens_switch() -> None:
    app = QApplication.instance() or QApplication([])
    rail = ScreenerLensRail()
    called: list[bool] = []
    rail.custom_requested.connect(lambda: called.append(True))
    rail.custom_button.click()
    assert called == [True]
    rail.close()
    app.processEvents()


def test_refresh_preserves_rail_scroll_when_counts_change() -> None:
    app = QApplication.instance() or QApplication([])
    rail = ScreenerLensRail()
    rail.resize(240, 180)
    rail.set_compact(False)
    items = tuple(ScreenerLensItem(str(i), f"組合 {i}") for i in range(25))
    rail.set_items(items, "0")
    rail.show()
    app.processEvents()
    scrollbar = rail.list_widget.verticalScrollBar()
    scrollbar.setValue(scrollbar.maximum() // 2)
    position = scrollbar.value()
    assert position > 0
    changed = tuple(ScreenerLensItem(item.key, item.label, "結果待更新") for item in items)
    rail.set_items(changed, "0")
    app.processEvents()
    assert scrollbar.value() == position
    rail.set_items(changed + (ScreenerLensItem("new", "新組合"),), "0")
    app.processEvents()
    assert scrollbar.value() == position
    rail.close()
    app.processEvents()
