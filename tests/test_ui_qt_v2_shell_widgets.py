from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton, QVBoxLayout, QWidget

from ui_qt.views.stock_lookup_landing import StockLookupLanding
from ui_qt.widgets.global_search_bar import GlobalSearchBar
from ui_qt.widgets.workspace_subnav import WorkspaceSubnav


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance()
    return instance if instance is not None else QApplication(sys.argv)


def test_workspace_subnav_emits_only_when_route_changes(app: QApplication) -> None:
    subnav = WorkspaceSubnav()
    emitted: list[str] = []
    subnav.routeSelected.connect(emitted.append)
    subnav.set_routes((("overview", "總覽"), ("detail", "明細")))

    assert subnav.current_route == "overview"
    detail_button = subnav.findChild(QToolButton, "WorkspaceSubnavRoute_detail")
    assert detail_button is not None
    detail_button.click()
    detail_button.click()

    assert subnav.current_route == "detail"
    assert emitted == ["detail"]
    subnav.set_current_route("overview")
    assert emitted == ["detail"]


def test_workspace_subnav_rejects_more_than_five_routes(app: QApplication) -> None:
    subnav = WorkspaceSubnav()

    with pytest.raises(ValueError):
        subnav.set_routes(tuple((f"route-{index}", f"頁面 {index}") for index in range(6)))


def test_workspace_subnav_reflows_without_clipping_or_losing_selection(app: QApplication) -> None:
    subnav = WorkspaceSubnav()
    subnav.set_routes(
        (
            ("market", "市場分析"),
            ("realtime", "即時看盤"),
            ("themes", "產業與題材"),
            ("screener", "綜合選股"),
            ("lookup", "個股查詢"),
        )
    )
    subnav.show()
    subnav.set_current_route("screener")

    for width, expected_columns in ((1200, 5), (600, 2), (280, 1)):
        subnav.resize(width, 180)
        app.processEvents()
        assert subnav._column_count == expected_columns
        assert subnav.current_route == "screener"
        buttons = [subnav._buttons[route_id] for route_id, _label in subnav._routes]
        positions = [button.pos() for button in buttons]
        if expected_columns == 5:
            assert len({position.y() for position in positions}) == 1
        elif expected_columns == 2:
            assert positions[0].y() == positions[1].y()
            assert positions[2].y() == positions[3].y()
            assert positions[2].y() > positions[0].y()
        else:
            assert [position.y() for position in positions] == sorted(
                position.y() for position in positions
            )
        for button in buttons:
            assert button.mapTo(subnav, button.rect().bottomRight()).x() <= subnav.width()
    subnav.close()


def test_workspace_subnav_tab_entry_and_reverse_return(app: QApplication) -> None:
    host = QWidget()
    layout = QVBoxLayout(host)
    predecessor = QPushButton("搜尋", host)
    subnav = WorkspaceSubnav(host)
    layout.addWidget(predecessor)
    layout.addWidget(subnav)
    subnav.set_routes((("overview", "總覽"), ("detail", "明細")))
    subnav.set_tab_predecessor(predecessor)
    host.show()
    app.processEvents()

    current = subnav._buttons["overview"]
    other = subnav._buttons["detail"]
    assert current.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert other.focusPolicy() == Qt.FocusPolicy.NoFocus

    predecessor.setFocus()
    QTest.keyClick(predecessor, Qt.Key.Key_Tab)
    app.processEvents()
    assert QApplication.focusWidget() is current

    QTest.keyClick(current, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()
    assert QApplication.focusWidget() is predecessor
    host.close()


def test_workspace_subnav_rebuild_and_programmatic_route_rewire_tab_order(app: QApplication) -> None:
    host = QWidget()
    layout = QVBoxLayout(host)
    predecessor = QPushButton("搜尋", host)
    subnav = WorkspaceSubnav(host)
    layout.addWidget(predecessor)
    layout.addWidget(subnav)
    emitted: list[str] = []
    subnav.routeSelected.connect(emitted.append)
    subnav.set_tab_predecessor(predecessor)
    subnav.set_routes((("overview", "總覽"), ("detail", "明細")))
    subnav.set_current_route("detail")
    assert subnav._buttons["detail"].focusPolicy() == Qt.FocusPolicy.TabFocus
    assert subnav._buttons["overview"].focusPolicy() == Qt.FocusPolicy.NoFocus
    assert emitted == []

    subnav.set_routes((("detail", "明細"), ("history", "歷史")))
    host.show()
    app.processEvents()
    current = subnav._buttons["detail"]
    assert current.focusPolicy() == Qt.FocusPolicy.TabFocus
    predecessor.setFocus()
    QTest.keyClick(predecessor, Qt.Key.Key_Tab)
    app.processEvents()
    assert QApplication.focusWidget() is current
    assert emitted == []
    host.close()


def test_workspace_subnav_does_not_promote_disabled_current_route(app: QApplication) -> None:
    subnav = WorkspaceSubnav()
    subnav.set_routes((("overview", "總覽"), ("detail", "明細")))
    disabled = subnav._buttons["overview"]
    disabled.setEnabled(False)
    subnav.set_current_route("overview")

    assert not disabled.isEnabled()
    assert disabled.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert subnav._buttons["detail"].focusPolicy() == Qt.FocusPolicy.NoFocus
    assert disabled.isChecked()


def test_global_search_bar_ignores_blank_query_and_emits_original_text(app: QApplication) -> None:
    search_bar = GlobalSearchBar()
    emitted: list[str] = []
    search_bar.searchRequested.connect(emitted.append)

    search_bar.search_edit.setText("   \t")
    search_bar.search_button.click()
    assert emitted == []

    original_query = "  2330 台積電  "
    search_bar.search_edit.setText(original_query)
    search_bar.search_edit.returnPressed.emit()

    assert emitted == [original_query]


def test_global_search_bar_exposes_context_and_focus_entrypoint(app: QApplication) -> None:
    search_bar = GlobalSearchBar()
    assert search_bar.context_label.text() == "各資料域日期依頁面標示"
    search_bar.set_context_label("行情資料截至 2026-10-20")
    assert search_bar.context_label.text() == "行情資料截至 2026-10-20"

    search_bar.show()
    search_bar.focus_search()
    app.processEvents()
    assert search_bar.search_edit.hasFocus()


def test_stock_lookup_landing_submits_only_nonempty_trimmed_query(app: QApplication) -> None:
    landing = StockLookupLanding()
    emitted: list[str] = []
    landing.searchRequested.connect(emitted.append)

    landing.query_edit.setText("  \t  ")
    landing.submit_button.click()
    assert emitted == []

    landing.query_edit.setText("  台積電  ")
    landing.query_edit.returnPressed.emit()
    assert emitted == ["台積電"]


def test_stock_lookup_samples_reflow_and_emit_exact_code(app: QApplication) -> None:
    landing = StockLookupLanding(embedded_search=False)
    emitted: list[str] = []
    landing.stockSelected.connect(emitted.append)
    landing.resize(1000, 650)
    landing.show()
    app.processEvents()
    landing.resize(420, 650)
    app.processEvents()

    buttons = landing._quick_buttons
    assert buttons[0].y() < buttons[-1].y()
    assert all(button.parentWidget().rect().contains(button.geometry()) for button in buttons)
    buttons[1].click()
    assert emitted == ["0050"]
    landing.close()


def test_stock_lookup_watchlist_and_recent_click_work_without_embedded_search(app: QApplication) -> None:
    from PySide6.QtWidgets import QPushButton

    landing = StockLookupLanding(embedded_search=False)
    emitted: list[str] = []
    landing.stockSelected.connect(emitted.append)
    landing.set_watchlist_entries([("1225", "福懋油"), ("2330", "台積電")])
    landing.record_recent_query("2382", "廣達", data_date="2026-11-30")

    wl_buttons = landing._watchlist_buttons_host.findChildren(QPushButton)
    rc_buttons = landing._recent_buttons_host.findChildren(QPushButton)
    assert len(wl_buttons) == 2
    assert len(rc_buttons) == 1
    wl_buttons[0].click()
    rc_buttons[0].click()
    assert emitted == ["1225", "2382"]
    landing.close()
