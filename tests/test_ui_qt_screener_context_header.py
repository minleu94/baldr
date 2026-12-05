"""固定摘要列不因狀態刷新改變高度，也不把面板操作轉成查詢。"""

from PySide6.QtWidgets import QApplication

from ui_qt.widgets.screener_context_header import ScreenerContextHeader


def test_status_updates_keep_height_and_actions_separate() -> None:
    app = QApplication.instance() or QApplication([])
    header = ScreenerContextHeader()
    panels: list[str] = []
    queries: list[bool] = []
    header.panel_requested.connect(panels.append)
    header.query_requested.connect(lambda: queries.append(True))
    header.set_status(source="月營收研究", decision_date="2026-11-20", data_date=None,
                      source_state="已核驗", quality="可得時間未知", conditions_changed=True)
    height = header.height()
    assert "尚未套用" in header.notice_label.accessibleName()
    assert "資料日：未知" in header.date_label.accessibleName()
    header.set_status(source="較長的研究來源說明" * 20, decision_date=None, data_date=None,
                      source_state="部分降級", quality="未知", conditions_changed=None)
    assert header.height() == height
    assert "部分降級" in header.status_label.accessibleName()
    assert "狀態未知" in header.notice_label.accessibleName()
    header.source_button.click()
    header.conditions_button.click()
    header.funnel_button.click()
    assert panels == ["source", "conditions", "funnel"]
    assert queries == []
    header.query_button.click()
    assert queries == [True]
    header.close()
    app.processEvents()


def test_split_window_keeps_two_summary_lines_and_one_action_row() -> None:
    app = QApplication.instance() or QApplication([])
    header = ScreenerContextHeader()
    header.resize(375, 200)
    header.set_status(source="月營收研究", decision_date="2026-11-20", data_date=None,
                      source_state="已核驗", quality="未知", conditions_changed=True)
    header.show()
    app.processEvents()
    assert header.summary_grid.getItemPosition(header.summary_grid.indexOf(header.date_label))[0] == 0
    assert header.status_grid.getItemPosition(header.status_grid.indexOf(header.notice_label))[0] == 0
    assert all(header.actions.getItemPosition(header.actions.indexOf(button))[0] == 0 for button in header.buttons)
    assert header.date_label.accessibleName() == "決策日：2026-11-20｜資料日：未知"
    assert "尚未套用" in header.notice_label.accessibleName()
    assert "尚未套用" in header.notice_label.text()
    assert "非推薦" in header.notice_label.text()
    assert all(button.isVisible() and header.rect().contains(button.geometry()) for button in header.buttons)
    assert all(left.geometry().right() < right.geometry().left() for left, right in zip(header.buttons, header.buttons[1:]))
    header.close()
    app.processEvents()


def test_medium_width_keeps_quality_and_dirty_warning_readable() -> None:
    app = QApplication.instance() or QApplication([])
    header = ScreenerContextHeader()
    header.resize(853, 200)
    header.set_status(source="月營收研究｜官方＋技術", decision_date="2026-11-20", data_date=None,
                      source_state="已核驗／部分降級", quality="可得時間未知", conditions_changed=True)
    header.show()
    app.processEvents()
    assert "可得時間未知" in header.status_label.text()
    assert "尚未套用" in header.notice_label.text()
    header.close()
    app.processEvents()


def test_context_header_displays_loaded_version_when_provided() -> None:
    app = QApplication.instance() or QApplication([])
    header = ScreenerContextHeader()
    header.resize(375, 200)
    header.set_status(
        source="技術規則",
        decision_date="2026-11-30",
        data_date="2026-11-28",
        source_state="已核驗",
        quality="完整",
        conditions_changed=False,
        version="snap-20261128-v1",
    )
    header.show()
    app.processEvents()
    assert header.version_label.text() == "版本：snap-20261128-v1"
    assert "資料日：2026-11-28" in header.date_label.accessibleName()
    header.set_status(
        source="技術規則", decision_date=None, data_date=None, source_state="尚未載入",
        quality=None, conditions_changed=None,
    )
    assert header.version_label.isHidden()
    assert not header.version_label.toolTip()
    header.close()
    app.processEvents()


def test_widget_layout_handles_callable_and_property_layout() -> None:
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    from ui_qt.views.unified_screener_workspace import UnifiedScreenerWorkspace

    app = QApplication.instance() or QApplication([])

    class _PropertyLayoutWidget(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.layout = QVBoxLayout(self)

    native = QWidget()
    native_layout = QVBoxLayout(native)
    prop_widget = _PropertyLayoutWidget()

    assert UnifiedScreenerWorkspace._widget_layout(native) is native_layout
    assert UnifiedScreenerWorkspace._widget_layout(prop_widget) is prop_widget.layout
    UnifiedScreenerWorkspace._activate_widget_hierarchy(prop_widget)

    native.close()
    prop_widget.close()
    app.processEvents()
