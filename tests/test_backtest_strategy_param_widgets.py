import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QSpinBox

from ui_qt.views.backtest.strategy_param_widgets import make_strategy_param_widget


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _choices(combo, name, choices):
    for choice in choices:
        combo.addItem(f"顯示 {choice}", str(choice))


def _select(combo, value):
    combo.setCurrentIndex(combo.findData(str(value)))


def test_quantile_choice_keeps_raw_identity_and_display_name(qapp):
    widget, label = make_strategy_param_widget(
        "threshold_mode", "quantile", {"threshold_mode": "門檻模式"}, _choices, _select
    )
    assert isinstance(widget, QComboBox)
    assert label == "門檻模式"
    assert widget.currentText() == "顯示 quantile"
    assert widget.currentData() == "quantile"


def test_quantile_bounds_and_numeric_values_survive(qapp):
    bp, _ = make_strategy_param_widget("buy_quantile_bp", 8000, {}, _choices, _select)
    warmup, _ = make_strategy_param_widget("quantile_warmup_observations", 60, {}, _choices, _select)
    threshold, _ = make_strategy_param_widget("limit", 0.25, {}, _choices, _select)
    assert isinstance(bp, QSpinBox) and (bp.minimum(), bp.maximum(), bp.value()) == (0, 10000, 8000)
    assert isinstance(warmup, QSpinBox) and (warmup.minimum(), warmup.maximum(), warmup.value()) == (60, 60, 60)
    assert isinstance(threshold, QDoubleSpinBox) and threshold.value() == 0.25
