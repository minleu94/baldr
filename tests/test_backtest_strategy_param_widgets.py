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


def test_optimization_collection_preserves_choice_and_integer_and_float_ranges(qapp):
    from types import SimpleNamespace
    from ui_qt.views.backtest.optimization_form import collect_optimization_parameters

    mode = lambda text: SimpleNamespace(currentText=lambda: text)
    fixed = QComboBox()
    fixed.addItem("顯示 quantile", "quantile")
    integer_min, integer_max, integer_step = QSpinBox(), QSpinBox(), QSpinBox()
    integer_min.setValue(2)
    integer_max.setValue(8)
    integer_step.setValue(2)
    float_min, float_max, float_step = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
    float_min.setValue(0.25)
    float_max.setValue(0.75)
    float_step.setValue(0.25)
    ranges, base = collect_optimization_parameters(
        {
            "threshold_mode": {"mode": mode("固定值"), "fixed": fixed},
            "window": {"mode": mode("範圍"), "type": "int", "min": integer_min, "max": integer_max, "step": integer_step},
            "weight": {"mode": mode("範圍"), "type": "float", "min": float_min, "max": float_max, "step": float_step},
        },
        lambda combo: str(combo.currentData()),
    )
    assert base == {"threshold_mode": "quantile"}
    assert (ranges["window"].type, ranges["window"].min, ranges["window"].max, ranges["window"].step) == ("int", 2, 8, 2)
    assert (ranges["weight"].type, ranges["weight"].min, ranges["weight"].max, ranges["weight"].step) == ("float", 0.25, 0.75, 0.25)


def test_default_strategy_configs_do_not_share_nested_mutable_values():
    from ui_qt.views.backtest.helpers import default_strategy_config

    first = default_strategy_config()
    second = default_strategy_config()
    first["technical"]["trend"]["ma"]["windows"].append(120)
    first["filters"]["custom"] = True
    assert second["technical"]["trend"]["ma"]["windows"] == [5, 10, 20, 60]
    assert second["filters"] == {}
    assert second["signals"]["weights"] == {"pattern": 0.30, "technical": 0.50, "volume": 0.20}
