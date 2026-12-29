import os
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from ui_qt.views.backtest.execution_options import read_position_options, read_trade_options
from ui_qt.views.backtest_view import BacktestView


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _value(value):
    return SimpleNamespace(value=lambda: value)


def _text(value):
    return SimpleNamespace(currentText=lambda: value)


def test_atr_stop_options_keep_missing_and_positive_values():
    options = read_trade_options(
        _value(1000000), _value(14.25), _value(5), _text("close"), _text("ATR 倍數模式"),
        lambda: _value(4), lambda: _value(8), lambda: _value(0), lambda: _value(2.5),
    )
    assert options == {
        "capital": 1000000, "fee_bps": 14.25, "slippage_bps": 5,
        "execution_price": "close", "stop_loss_pct": None, "take_profit_pct": None,
        "stop_loss_atr_mult": None, "take_profit_atr_mult": 2.5,
    }


def _unused():
    raise AssertionError("inactive control must not be read")


def test_inactive_execution_controls_are_not_accessed():
    trade = read_trade_options(
        _value(1), _value(0), _value(0), _text("next_open"), _text("百分比模式"),
        lambda: _value(5), lambda: _value(0), _unused, _unused,
    )
    assert trade["stop_loss_pct"] == 0.05 and trade["take_profit_pct"] is None
    checked = lambda value: SimpleNamespace(isChecked=lambda: value)
    position = read_position_options(
        _text("全倉"), _unused, _unused, checked(True), checked(False),
        _value(5), _value(0), _text("等權重"), checked(False), checked(False), _unused,
    )
    assert position["fixed_amount"] is None and position["risk_pct"] is None
    assert position["reentry_cooldown_days"] == 0


@pytest.mark.parametrize("batch", [False, True])
def test_single_and_batch_receive_same_execution_options(qapp, monkeypatch, batch):
    view = BacktestView(MagicMock(), config=None, batch_backtest_service=MagicMock())
    view.research_lab_mode_combo.setCurrentIndex(view.research_lab_mode_combo.findData("single_stock"))
    view.strategy_combo.addItem("測試策略", "test-strategy")
    view.strategy_combo.setCurrentIndex(view.strategy_combo.findData("test-strategy"))
    view.stop_profit_mode_combo.setCurrentText("百分比模式")
    view.stop_loss_input.setValue(5)
    view.take_profit_input.setValue(10)
    view.sizing_mode_combo.setCurrentText("風險百分比")
    view.risk_pct_input.setValue(2)
    view.max_positions_input.setValue(3)
    view.position_sizing_combo.setCurrentText("分數加權")
    view.allow_reentry_checkbox.setChecked(False)
    monkeypatch.setattr(view, "_get_stock_codes", lambda: ["2330", "2317"] if batch else ["2330"])
    monkeypatch.setattr(view, "_get_strategy_params", lambda: {})
    monkeypatch.setattr(BacktestView, "_selected_strategy_spec", lambda _self, _params: object())
    dispatch = MagicMock()
    monkeypatch.setattr(view, "_execute_batch_backtest", dispatch)
    monkeypatch.setattr(view, "_start_research_worker", lambda: None)
    try:
        view._execute_backtest()
        values = dispatch.call_args.kwargs if batch else view.current_run_params
        assert values["execution_price"] == "next_open"
        assert values["stop_loss_pct"] == 0.05
        assert values["take_profit_pct"] == 0.1
        assert values["stop_loss_atr_mult"] is None
        assert values["sizing_mode"] == "risk_based"
        assert values["risk_pct"] == 0.02
        assert values["fixed_amount"] is None
        assert values["max_positions"] == 3
        assert values["position_sizing"] == "score_weight"
        assert values["allow_reentry"] is False
        assert values["reentry_cooldown_days"] == 0
    finally:
        view.close()
