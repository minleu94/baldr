"""回歸測試：高價股零股回測、資金不足診斷、表格複製、PageFinder 鍵盤導覽與卡片無障礙。"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QTableView, QWidget

from backtest_module.broker_simulator import BrokerConfig, BrokerSimulator
from ui_qt.views.backtest_view import BacktestView
from ui_qt.widgets.monthly_return_heatmap import _EquityDrawdownCanvas
from ui_qt.widgets.page_finder import PageFinder
from ui_qt.widgets.table_style import apply_financial_table_style, copy_selected_table_cells
from ui_qt.widgets.theme_widgets import ClickableCard


@pytest.fixture
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def _high_price_signal_frame(day3_open: float = 1280.0) -> pd.DataFrame:
    dates = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"])
    return pd.DataFrame(
        {
            "開盤價": [1250.0, 1250.0, day3_open, 1300.0],
            "收盤價": [1250.0, 1260.0, day3_open, 1300.0],
            "成交股數": [50_000_000, 50_000_000, 50_000_000, 50_000_000],
            "signal": [1, 0, -1, 0],
        },
        index=dates,
    )


def test_high_price_stock_board_lot_records_insufficient_cash_diagnostic() -> None:
    """100 萬本金買 1,250 元高價股：整張（1000 股）應 0 成交並明確記錄資金不足原因。"""
    broker = BrokerSimulator(BrokerConfig(lot_size=1000, execution_price="next_open"))
    trades, _curve = broker.run(_high_price_signal_frame(), initial_capital=1_000_000)
    assert trades == []
    assert broker.execution_diagnostics
    diag = broker.execution_diagnostics[0]
    assert diag["reason"] == "insufficient_cash_for_lot"
    assert diag["lot_size"] == 1000
    assert float(diag["min_lot_cost"]) > float(diag["available_budget"])


def test_high_price_stock_odd_lot_trades_exact_shares_without_lookahead() -> None:
    """100 萬本金買 1,250 元高價股：零股（1 股）應正常成交且不受未來日開盤擾動影響。"""
    frame_a = _high_price_signal_frame(day3_open=1280.0)
    frame_b = _high_price_signal_frame(day3_open=1500.0)
    broker_a = BrokerSimulator(BrokerConfig(lot_size=1, execution_price="next_open"))
    broker_b = BrokerSimulator(BrokerConfig(lot_size=1, execution_price="next_open"))
    trades_a, curve_a = broker_a.run(frame_a, initial_capital=1_000_000)
    trades_b, _curve_b = broker_b.run(frame_b, initial_capital=1_000_000)

    assert len(trades_a) >= 1
    buy_a = next(t for t in trades_a if t.type == "buy")
    buy_b = next(t for t in trades_b if t.type == "buy")
    assert 0 < buy_a.shares < 1000
    # 未來日（第 3 日）開盤價改變，不得影響第 2 日買進成交股數與價格（no-look-ahead）
    assert buy_a.shares == buy_b.shares
    assert buy_a.price == buy_b.price
    assert buy_a.date == buy_b.date
    assert (curve_a["cash"] >= 0).all()


def test_backtest_config_defaults_to_odd_lot_and_has_capital_presets(qt_app, test_config) -> None:
    view = BacktestView(backtest_service=MagicMock(), config=test_config)
    try:
        assert view.trade_unit_combo is not None
        assert view._selected_lot_size() == 1
        assert "零股" in view.config_panel.config_quick_context_label.text()
        assert "零股" in view.config_panel.risk_assumption_summary.text()
        btn_300w = view.config_panel.findChild(QWidget, "backtestCapitalPreset_3000000")
        assert btn_300w is not None
        btn_300w.click()
        assert view.capital_input.value() == 3_000_000
        view.trade_unit_combo.setCurrentIndex(1)
        assert view._selected_lot_size() == 1000
        assert "整張" in view.config_panel.config_quick_context_label.text()
    finally:
        view.close()


def test_backtest_zero_trade_banner_mentions_lot_size_shortage(qt_app, test_config) -> None:
    from app_module.dtos import BacktestReportDTO

    view = BacktestView(backtest_service=MagicMock(), config=test_config)
    try:
        report = BacktestReportDTO(
            total_return=0.0,
            annual_return=0.0,
            max_drawdown=0.0,
            sharpe_ratio=0.0,
            win_rate=0.0,
            total_trades=0,
            expectancy=0.0,
            details={
                "stock_code": "2330",
                "lot_size": 1000,
                "initial_capital": 1_000_000,
                "terminal_position": 0,
                "trade_list": pd.DataFrame(),
                "execution_diagnostics": [
                    {
                        "reason": "insufficient_cash_for_lot",
                        "lot_size": 1000,
                        "min_lot_cost": "1252406.25",
                        "available_budget": "1000000.00",
                    }
                ],
            },
        )
        view._on_backtest_finished(report)
        text = view.summary_text.toPlainText()
        assert "資金不足以買進 1 交易單位" in text
        assert "零股" in text
    finally:
        view.close()


def test_table_copy_selected_cells_tsv(qt_app) -> None:
    table = QTableView()
    apply_financial_table_style(table)
    model = QStandardItemModel(2, 2)
    model.setItem(0, 0, QStandardItem("2330"))
    model.setItem(0, 1, QStandardItem("台積電"))
    model.setItem(1, 0, QStandardItem("2454"))
    model.setItem(1, 1, QStandardItem("聯發科"))
    table.setModel(model)
    table.selectRow(0)
    tsv = copy_selected_table_cells(table)
    assert tsv == "2330\t台積電"
    assert QApplication.clipboard().text() == "2330\t台積電"
    table.close()


def test_page_finder_supports_clear_button_and_arrow_keys(qt_app) -> None:
    host = QWidget()
    page = QWidget(host)
    btn1 = QWidget(page)
    del btn1
    from PySide6.QtWidgets import QPushButton

    b1 = QPushButton("第一個按鈕", page)
    b2 = QPushButton("第二個按鈕", page)
    b1.setVisible(True)
    b2.setVisible(True)
    page.show()

    class _FakeShell(QWidget):
        route_id = "overview"

        def __init__(self):
            super().__init__()
            self.host = type("_Host", (), {"workspace_stack": type("_Stack", (), {"currentWidget": staticmethod(lambda: page)})()})()

        def activate_route(self, _route: str) -> None:
            pass

    shell = _FakeShell()
    finder = PageFinder(shell)
    finder.open_finder()
    try:
        dialog = finder.dialog
        assert dialog is not None
        entry = dialog.findChild(QLineEdit)
        menu = dialog.findChild(QListWidget, "pageFinderChoices")
        assert entry is not None and menu is not None
        assert entry.isClearButtonEnabled()
        assert entry.accessibleName()
        initial_row = menu.currentRow()
        QTest.keyClick(entry, Qt.Key.Key_Down)
        assert menu.currentRow() == (initial_row + 1) % menu.count()
        QTest.keyClick(entry, Qt.Key.Key_Up)
        assert menu.currentRow() == initial_row
    finally:
        if finder.dialog is not None:
            finder.dialog.close()
        shell.close()
        host.close()


def test_clickable_card_and_equity_canvas_keyboard_activation(qt_app) -> None:
    card = ClickableCard(3)
    card_hits: list[int] = []
    card.clicked.connect(card_hits.append)
    assert card.focusPolicy() == Qt.FocusPolicy.StrongFocus
    QTest.keyClick(card, Qt.Key.Key_Return)
    QTest.keyClick(card, Qt.Key.Key_Space)
    assert card_hits == [3, 3]
    card.close()

    canvas = _EquityDrawdownCanvas()
    canvas_hits: list[bool] = []
    canvas.clicked.connect(lambda: canvas_hits.append(True))
    assert canvas.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert canvas.accessibleName()
    QTest.keyClick(canvas, Qt.Key.Key_Enter)
    QTest.keyClick(canvas, Qt.Key.Key_Space)
    assert canvas_hits == [True, True]
    canvas.close()
